# SPICA — Survey Pipeline for Identifying Celestial Anomalies

**Ersteller: CHFDev – Christian Franke**
**Repository: https://github.com/Chris140280/SPICA**

Autonomer Himmels-Crawler, der Pan-STARRS (PS1) systematisch in HEALPix-Kacheln
durchsucht und gefundene Objekte mit den Referenzkatalogen **SIMBAD**, **Gaia DR3**
und **NED** abgleicht. Alles, was in keinem erreichbaren Referenzkatalog steht,
wird als Kandidat in einer lokalen SQLite-Datenbank gespeichert – inklusive
Vorschaubildern (Cutouts) für die visuelle Prüfung.

## Fertige Pakete (Release 0.8.0)

Fertig installierbare Pakete gibt es auf der [Release-Seite](https://github.com/Chris140280/SPICA/releases/latest):

| Paket | Plattform | Voraussetzungen |
|---|---|---|
| `SPICA-Setup-0.8.0.exe` | Windows 10/11 (x86-64) | keine – alles enthalten |
| `SPICA-0.8.0-macos-arm64.dmg` | macOS 13+ (Apple Silicon, M1/M2/M3/M4) | keine – alles enthalten; unsigniert, erster Start per Rechtsklick → „Öffnen“ |
| `spica_0.8.0_universal_amd64.deb` | Linux x86-64: Ubuntu 22.04/24.04/26.04, Mint 21/22/23, Debian 12/13 | Python 3.10–3.14, `python3-venv`, `python3-tk` |
| `spica_0.8.0_universal_arm64.deb` | Linux ARM64: Raspberry Pi 4/5 (Pi OS Bookworm/Trixie), Ubuntu ARM | Python 3.11–3.13, `python3-venv`, `python3-tk` |

### Windows

Setup herunterladen und starten – installiert SPICA inklusive aller
Abhängigkeiten und legt Startmenü-/Desktop-Verknüpfungen an.

### Linux (Debian, Ubuntu, Mint, Raspberry Pi OS)

```bash
sudo dpkg -i spica_0.8.0_universal_amd64.deb    # x86-64
# bzw. auf dem Raspberry Pi 4/5:
sudo dpkg -i spica_0.8.0_universal_arm64.deb    # ARM64

spica        # grafische Oberfläche
spica-cli    # Kommandozeile (scan, verify, status, report, ...)
```

Die Debian-Pakete installieren alle Python-Abhängigkeiten **offline** aus einem
mitgelieferten Wheelhouse: Die Postinstall-Routine erkennt das System-Python,
baut ein venv unter `/opt/spica/venv` und legt die Starter `spica` und
`spica-cli` sowie einen Desktop-Eintrag an. Benutzerdaten liegen XDG-konform
unter `~/.local/share/spica`. Deinstallation: `sudo dpkg -r spica`.

### macOS (Apple Silicon)

```bash
# DMG herunterladen und öffnen, dann SPICA.app in den Programme-Ordner ziehen
open SPICA-0.8.0-macos-arm64.dmg
```

Das DMG enthält `SPICA.app` (grafische Oberfläche, inkl. aller Abhängigkeiten
und des Tycho-2-Katalogs) sowie `SPICA-CLI/` (Kommandozeile, Aufruf über das
Terminal: `SPICA-CLI/SPICA-CLI status`). Die App ist **nicht code-signiert**:
Beim ersten Start meldet Gatekeeper eine Warnung — dann im Finder
**Rechtsklick → „Öffnen“** wählen und bestätigen. Benutzerdaten liegen
XDG-konform unter `~/.local/share/spica` (wie unter Linux).

### Aus dem Quellcode

Siehe [Installation aus dem Quellcode](#installation-aus-dem-quellcode).

**Version 0.8.0** – wissenschaftliche Absicherung, helles Theme, aufgeräumte GUI:

- **Multiple-Testing-Korrektur (FDR)** (`spica/fdr.py`): Die p-Werte der Farb- und
  Variabilitäts-Tests werden nach Benjamini-Hochberg auf q-Werte korrigiert
  (False Discovery Rate) — automatisch nach jedem Scan über alle aktiven
  Kandidaten, manuell via CLI `fdr`. q ≥ `fdr_alpha` (0,05) gilt als nicht mehr
  signifikant und wird im Evidenz-Score (jetzt v1.2) mit Begründung abgewertet;
  neue DB-Spalten `farb_p`/`farb_q`, `var_p`/`var_q`, neue Export-Spalten
- **Datengeschätzter stellarer Lokkus** (`spica/locus.py`): Zentrum und Kovarianz
  der stellaren Hauptsequenz in (g−r, r−i) werden pro HEALPix-Kachel aus den
  PS1-Punktquellen robust geschätzt (Median + Sigma-Clipping) und in der DB
  gecacht (Tabelle `kachel_locus`); Fallback auf die Config-Werte bei zu wenigen
  Sternen (`locus_min_sterne`, Standard 50). Die Mahalanobis-Distanz zum
  Kachel-Lokkus wird pro Kandidat gespeichert (`farb_d`)
- **Validierung gegen den Referenzdatensatz** (`spica/validierung.py`): CLI
  `validierung` rechnet den Evidenz-Score gegen die menschlich bewerteten
  Kandidaten („interessant“/„verworfen“): Sensitivität, Spezifität, Precision,
  F1 und ROC-AUC; `--csv` exportiert den Referenzdatensatz mit Scores für
  externe Labels
- **Optionales helles Theme** (`spica/theme.py`): Umschaltbar über einen Button
  in der Sidebar (Wahl wird gespeichert) oder `helles_theme` in der Config.
  Schrift- und Hintergrundfarben passen sich automatisch an — inklusive
  WCAG-Kontrastberechnung für Schrift auf farbigen Hintergründen, Treeview,
  Handbuch-Text und allen matplotlib-Plots (Lichtkurve, Spektrum, Farb-Diagramm)
- **Scan-Animation entfernt**: Das Dashboard zeigt das Live-Log jetzt über die
  volle Breite; `spica/scanmap.py` und das Config-Flag `scanmap_aktiv` entfallen
- **Scandatum-Spalte** in der Kandidatenliste (Datum der ersten Sichtung,
  sortierbar)
- **Log-Filter im Scan-Tab** (alle/Fehler/Warnungen/Kandidaten) und
  Zwei-Schritt-Update-Dialog (Download → Setup starten) aus der
  Wartung zwischen 0.7.0 und 0.8.0
- **Handbuch auf 14 Kapitel erweitert** (neues Kapitel „Wissenschaftliche
  Prüfung“), zahlreiche GUI-Bugfixes (Race Conditions in Queue-Handlern,
  Escape-Dialogverhalten, Config-Editor-Validierung)

**Version 0.7.0** – Tycho-2 Offline-Katalog, NVSS-Radioquelle, Kandidatenrate halbiert:

- **Tycho-2 als lokaler Offline-Katalog** (`spica/catalogs/tycho.py`): 2,45 Mio. Sterne
  (VT bis ~11 mag) liegen komprimiert (~42 MB) im Bundle/Installer; Multi-Pfad-Suche
  (Config, EXE-Verzeichnis, `_internal/data`, `/opt/spica/data`, `~/.spica`),
  Gzip-Unterstützung; dient als Helligkeits-Vorfilter und Crossmatch-Referenz
  (`nutze_tycho_lokal`, `tycho_match_radius_arcsec=15″`, CLI: `tycho`)
- **NVSS-Radiokatalog** (`spica/catalogs/tap_catalogs.py`): Crossmatch gegen
  NVSS (1,4 GHz, HEASARC TAP) als weitere Multiwellenlängen-Ausschlussquelle
  (`nutze_nvss`); DB-Flag wird zusammen mit VLASS geführt
- **Kandidatenrate deutlich reduziert** (7,5 % → 3,0 % in Testfeldern):
  `objInfoFlag`-Qualitätsfilter (Maske `0x40831000`), Gaia als einziger
  Limit-Katalog (SIMBAD/NED nur noch Bonus-Referenzen), Referenzhelligkeit
  aus r-Band statt Minimum über g/r/i, Match-Radius 5″ (statt 3″),
  Deklinationsgrenze 75° (statt 88°) gegen High-Airmass-Artefakte an den Polen
- **Pro-Katalog-Matchradien** (`crossmatch.py`): `match_radien`-Dict erlaubt
  unterschiedliche Radien pro Referenzkatalog (Gaia 5″, SIMBAD/NED/Tycho 15″)
- **Robustere Katalog-Einheiten** (`spica/catalogs/common.py`): hourangle-Fallback
  nur noch für `u.hour` (nicht alle Zeiteinheiten), Warnungs-Deduplizierung pro
  Spaltenobjekt statt globalem Set (kein Memory-Leak), NaN-Koordinaten-Warnung,
  klare Fehlermeldung bei nicht-numerischen Spalten
- **GUI-Fix:** PhotoImage-Garbage-Collection-Bug in der Detailansicht behoben

**Version 0.6.0** – wissenschaftliche Kandidatenprüfung und Follow-up-Planung:

- **Evidenz-Score** (`spica/evidenz.py`, v1.1): transparenter, versionierter Score
  pro Kandidat mit aufgeschlüsselten Komponenten (Kataloglücken, Farb-Auffälligkeit,
  Gaia-Konflikt, Variabilität, Multi-Filter-Abzug); als Spalte in der GUI-Liste,
  sortierbar, in Detailansicht und Export enthalten
- **Signifikanztests für Variabilität** (`spica/signifikanz.py`): χ²-Test,
  Stetson-J-Index und Mahalanobis-Distanz über die PS1-Einzelepochen; Werte in der
  DB (`var_chi2`, `var_stetson`), aktivierbar über `variabilitaet_signifikanz_aktiv`
- **Likelihood-Ratio-Crossmatch** (`crossmatch.py`): alternative Matching-Methode
  statt festem Radius, die Positionsfehler und lokale Quelldichte berücksichtigt
  (`match_modus="likelihood"`, `match_lr_schwelle`, `match_positionsfehler_arcsec`)
- **Multi-Filter- und Qualitätsflags:** `objInfoFlag` und Filter-Anzahl (`n_filter`)
  aus PS1 MeanObject; Kandidaten mit zu wenigen Filtern werden markiert oder
  verworfen (`ps1_infoflag_aktiv`, `multifilter_min_bander`,
  `multifilter_hart_verwerfen`)
- **Fremdsurveys** (`spica/catalogs/fremdsurveys.py`): optionaler Abgleich gegen
  DECaLS, unWISE und Gaia XP (per TAP), um Kandidaten mit Gegenstücken in anderen
  Durchmusterungen zu erkennen (`nutze_decals`/`nutze_unwise`/`nutze_gaia_xp`,
  CLI: `fremdsurveys`)
- **Review-Protokoll** (`spica/review.py`): 6-Punkte-Checkliste pro Kandidat,
  Audit-Trail aller Review-Entscheidungen (DB-Tabelle `review_log`), Zweitprüfung
  mit Cohen's Kappa zur Übereinstimmungsmessung; GUI-Dialog „Protokoll“
- **Follow-up-Paket** (`spica/followup.py`): beobachtungsfertige Pakete mit
  Sichtfenstern (offline via astropy berechnet), Finding Charts und CSV+HTML,
  sortiert nach Evidenz; Observatorium konfigurierbar (Default: Wendelstein),
  GUI-Button „Follow-up…“, CLI: `followup`
- **ML-Ranking optional** (`spica/mlranking.py`): IsolationForest-Anomalie-Ranking
  als Priorisierungshilfe (`nutze_ml_ranking`, CLI: `mlrank`; benötigt
  scikit-learn – im Windows-EXE enthalten, sonst optional nachinstallierbar)
- **Katalog-Versions-Tracking** (`spica/katalogversionen.py`): die verwendeten
  Katalog-Versionen werden in der DB festgehalten (`katalog_versionen`) und im
  `status`-Befehl angezeigt – für Reproduzierbarkeit wissenschaftlicher Auswertungen
- **Fixes:** Layout-Oszillation beim Start behoben (Propagations-Hüllen entkoppeln
  Listen- und Detailbereich von der Grid-Spaltenverteilung; Regressionstest
  vorhanden) und RecursionError-Schutz für die customtkinter-Scrollbars
  (`spica/gui_schutz.py`)

**Version 0.5.3** – Bedienbarkeit, Export und adaptive Oberfläche:

- **Export als Hintergrundjob** mit Streaming-Schreibern: die GUI bleibt bei
  großen Kandidatenlisten reaktionsfähig; optional eine Datei pro HEALPix-Kachel
  (plus Index) statt einer Riesendatei
- **Adaptive Oberfläche:** umbrechendes Button-Layout (FlowFrame), Treeview mit
  horizontaler Scrollbar und proportionaler Spaltenskalierung, adaptive
  Detailbreite, Mindestfenstergröße 1000×640
- **Shortcut-Übersicht** hinter eigenem Button und auf F1; Export-Dialog merkt
  sich die letzte Auswahl; sauberes Beenden mit Worker-Join
- **SPICA_DATA_DIR:** Umgebungsvariable überschreibt den Benutzerdaten-Ordner
  (praktisch für Test-Builds)
- **Katalog-Helfer:** VOTable-Einheit "h" (Stunden) wird bei Winkel-Zielen als
  hourangle interpretiert (1 h = 15°); Warnung bei fehlender Einheiten-Info nur
  noch einmal pro Spalte
- **Tk-Dialoge nur im GUI-Thread** (Lichtkurven-/Spektrum-Export); neue Module
  `gui_common.py`/`gui_frames.py`; `crawler.py` in Teilschritte zerlegt
- **DB-Index** `idx_kandidaten_pixel` für schnellere Listenabfragen

**Version 0.5.2** – Linux-Unterstützung und universelle Debian-Pakete:

- **Universelle .deb-Pakete** für amd64 (Python 3.10–3.14) und ARM64/Raspberry
  Pi 4/5 (Python 3.11–3.13) mit Offline-Installation aus Wheelhouse
- **Linux-Pfade:** Benutzerdaten XDG-konform unter `~/.local/share/spica`
- **scipy als Abhängigkeit ergänzt** (wird vom astropy-Koordinaten-Matching
  im Crossmatch benötigt)

**Version 0.5.1** – Hilfe-Handbuch (13 Kapitel) in der GUI, Scan-Animation im
Dashboard, SIMBAD-Mirror-Failover, Scan-Planer springt automatisch zur nächsten
offenen Kachel, PS1-Totalausfallschutz.

**Version 0.5.0** – Scan-Vorfilter (Polkappe, galaktische Breite, PS1-Fußabdruck
schon im Planer), Auto-Update-Dialog mit SHA256-verifiziertem Download.

**Version 0.4.1** – Polkappen-Filter, Fehler-Backoff für Kacheln, adaptives
Rate-Limit.

**Version 0.4.0** – Datenablage unter `%LOCALAPPDATA%`, neue Filter und
Katalog-Prüfungen.

**Version 0.3.0** – große Feature-Erweiterung:

- **Online-Info pro Kandidat:** SIMBAD/NED/Gaia-Abfrage auf Knopfdruck (Objekttyp,
  Namen, Klassifikation, Eigenbewegung, Distanz), Ergebnis wird in der DB gecacht
- **Browser-Links:** SIMBAD, NED, Legacy Surveys und Aladin Lite (Online-Web-App)
  direkt aus der Detailansicht; **TNS-Check** (Transient Name Server)
- **Plots:** Lichtkurven der PS1-Epochen, Farb-Farb-Diagramm (g−r vs. r−i),
  SDSS-Spektren – jeweils als PNG exportierbar
- **Neue Bonus-Kataloge:** CatWISE2020, VLASS (Radio), eROSITA DR1 (Röntgen, via
  HEASARC-TAP; DR1 deckt nur die westliche galaktische Hemisphäre ab)
- **Update-Check** via GitHub-Releases (manuell + automatisch beim Start)
- **Backup & Restore:** automatische DB-Backups beim Start (mit Rotation),
  manueller Backup-Button, DB-Wiederherstellung im Programm
- **Live-Log im Dashboard** (Terminal-Ansicht aller Aufgaben)
- **Export** der kompletten Kandidatenliste als CSV, HTML oder XML (36 Spalten)
- **Batch-Review** (Mehrfachauswahl) und **Config-Editor** zur Laufzeit
- **Kandidatenflut weiter eingedämmt:** Farb-Promotion nur noch für Objekte
  heller als `farbe_promotion_max_mag` (Default 21 mag)

**Version 0.2.0** – die Kandidatenflut wird gezielt eingedämmt:

- **Katalog-Vollständigkeitsgrenzen:** Das Fehlen in Gaia/SIMBAD/NED zählt nur
  als „Kataloglücke“, wenn das Objekt *heller* als die Grenze des Katalogs ist.
- **Bonus-Kataloge (AllWISE, 2MASS, SDSS):** Ein Treffer verwirft den Kandidaten
  sofort (bekannter Infrarot-/Röntgen-Gegenpart).
- **Fehlerbewusster Morphologie-Filter:** Die PSF−Kron-Schwelle wird anhand der
  Magnitudenfehler und der Helligkeit dynamisch angehoben.
- **Farb-Cuts:** Objekte außerhalb des stellaren Lokkus in g−r/r−i werden
  markiert (QSO-/Exoten-Kandidaten).
- **Gaia-Klassifikationskonflikt:** Gaia sagt „Stern“, PS1-Morphologie sagt
  „ausgedehnt“ → interessant widersprüchlicher Kandidat.
- **Zeitdomäne:** Variabilitätsanalyse über die PS1-Einzelepochen
  (Detection-Tabelle) auf Abruf pro Kandidat.
- **Paralleler Scan** mit globalen Rate-Limiting über alle Worker hinweg.

## Architektur

```
HEALPix-Raster (nside=64 → 49.152 Kacheln)
        │
        ▼
  pro Kachel:
  1. Pan-STARRS-Abfrage (MAST, MeanObject-Tabelle, nur benötigte Spalten,
     nDetections-Filter bereits serverseitig)
  2. Qualitätsfilter (gültige Position/Helligkeit)
  3. Helligkeitsfilter (Standard: beste PSF-Mag ≤ 22.5)
  4. Referenzabfrage: SIMBAD (Mirror-Failover), Gaia DR3, NED (TAP)
     plus Bonus-Kataloge: AllWISE, 2MASS (IRSA), SDSS
  5. Positionsabgleich (Match-Radius 3"): Objekte in KEINEM Katalog = Kandidat;
     Kataloglücken zählen nur oberhalb der Vollständigkeitsgrenze
  6. Bonus-Treffer (AllWISE/2MASS/SDSS) → Kandidat wird verworfen
  7. Morphologie-Flag: PSFMag − KronMag > dynamische Schwelle → ausgedehnt
  8. Farb-Flag: g−r / r−i außerhalb des stellaren Fensters → auffällig
  9. Gaia-Konflikt-Flag: Gaia="Stern" vs. PS1="ausgedehnt"
 10. Kandidaten als DB-Eintrag speichern (Text ist das Primärmedium;
     Vorschaubilder gibt es auf Abruf via `cutouts` für eine Shortlist)
        │
        ▼
  SQLite (data/spica.db, WAL-Modus): Kachel-Status + Kandidaten mit Prüf-Flags,
  Gründen, Sichtungszähler und menschlichem Review-Status
```

**Parallelisierung:** `scan` arbeitet standardmäßig mit mehreren Worker-Threads
(`worker_anzahl` in der Config, CLI: `--worker N`). Ein globaler, thread-sicherer
Rate-Limiter erzwingt über alle Worker hinweg einen Mindestabstand zwischen je
zwei Netz-Anfragen – die Archive werden trotz Parallelisierung geschont.

**Resume-Fähigkeit:** Jede bearbeitete Kachel wird in der Datenbank vermerkt.
Nach einem Absturz macht `scan` genau dort weiter. Kacheln mit Status `FEHLER`
oder `REFERENZ_FEHLT` werden beim nächsten Lauf automatisch wiederholt.

**Resilienz:** Netzwerkaufrufe werden mit exponentiellem Backoff wiederholt
(tenacity). Ist ein Referenzkatalog nicht erreichbar, werden Kandidaten trotzdem
gespeichert – aber mit `*_geprueft = 0` markiert. Der Modus `verify` holt diese
Prüfungen nach, sobald der Katalog wieder verfügbar ist.

## Installation aus dem Quellcode

Voraussetzung: Python 3.10+ (getestet 3.10–3.14) inkl. Tk.

```bash
py -m pip install -r requirements.txt        # Windows
python3 -m pip install -r requirements.txt   # Linux
```

(Getestet mit Python 3.14, astropy 8, astroquery 0.4.12, astropy-healpix 2,
tenacity 9, pyvo 1.10, scipy 1.18, customtkinter 6, pillow 13, matplotlib 3.11.
pytest 9 für die Testsuite. Optional: scikit-learn 1.10 für das ML-Ranking
(`mlrank`) – im Windows-EXE bereits enthalten. Benutzerdaten liegen unter Windows in
`%LOCALAPPDATA%\SPICA`, unter Linux XDG-konform in `~/.local/share/spica`.)

## Verwendung

### GUI (grafische Oberfläche)

```bash
py spica_gui.py          # oder: py run_spica.py gui
# Unter Linux (Debian-Paket): spica
```

Die GUI (customtkinter, hell/dunkel umschaltbar) bietet vier Bereiche:

- **Dashboard** – Datenbank-Statistik, Report-Erzeugung, SIMBAD-Nachprüfung,
  Update-Check, Backup/Restore, **Live-Log** aller Aufgaben
- **Scan** – Crawler mit Start-Kachel/Anzahl/nside/**Worker-Zahl** starten und
  stoppen, Live-Log (zusätzlich rotierende Logdatei `data/spica.log`)
- **Kandidaten** – filterbare Liste (nur ausgedehnte, nur variable, max. Mag,
  Review-Status, Limit) mit sortierbarer **Scandatum-Spalte** (erste Sichtung),
  Detailansicht, **Review-Workflow** (Status
  offen/interessant/verworfen, Notizfeld, Batch-Aktionen, **Protokoll-Dialog**
  mit Checkliste und Audit-Trail), **Evidenz-Spalte** mit Sortierung,
  **Variabilitäts-Prüfung** mit Signifikanztests
  und Lichtkurven-Plot, Cutout-Download, **Online-Info** (SIMBAD/NED/Gaia),
  **TNS-Check**, Browser-Links (SIMBAD/NED/Legacy/Aladin), SDSS-Spektrum,
  **Follow-up-Export** (Sichtfenster + Finding Charts), **Export als CSV/HTML/XML**
  und Farb-Farb-Diagramm
- **Info** – Über SPICA, Version, Ersteller

### Kommandozeile

```bash
# Statistik der lokalen Datenbank
py run_spica.py status

# 10 Kacheln ab ID 1000 scannen (Standard: nside=64, DB: data/spica.db)
py run_spica.py scan --start 1000 --anzahl 10

# Mit 8 parallelen Workern scannen
py run_spica.py scan --start 1000 --anzahl 10 --worker 8

# Alle Kacheln ab ID 0 (Vollbetrieb – dauert entsprechend lange)
py run_spica.py scan --start 0

# Offene Katalog-Abgleiche nachholen (sobald z. B. SIMBAD wieder erreichbar ist)
py run_spica.py verify --katalog simbad --limit 500
# auch moeglich: gaia, ned, allwise, twomass, sdss

# Kandidaten gegen SkyBoT pruefen (bekannte Asteroiden/Kometen zu den
# PS1-Beobachtungsepochen - filtert bewegte Sonnensystem-Objekte heraus)
py run_spica.py skybot --limit 500

# Kandidaten gegen ZTF Alert-Streams pruefen (ALeRCE/Fink, experimentell;
# erfordert nutze_alertstreams=True in der Config)
py run_spica.py aktivitaet --limit 500

# Lokalen Tycho-2-Katalog fuer den Offline-Vorfilter nachladen (einmalig)
py run_spica.py tycho --download

# Vorschaubilder nur auf Abruf: fuer die 20 hellsten Kandidaten overall
py run_spica.py cutouts --limit 20

# Variabilitaet eines Kandidaten pruefen (PS1-Einzelepochen)
py run_spica.py var --id 42

# Kandidaten gegen Fremdsurveys pruefen (DECaLS/unWISE/Gaia XP, optional)
py run_spica.py fremdsurveys --limit 500

# Beobachtungsfertiges Follow-up-Paket erzeugen (Sichtfenster + Finding Charts)
py run_spica.py followup --limit 50

# Optionales ML-Ranking der Kandidaten (IsolationForest, benoetigt scikit-learn)
py run_spica.py mlrank --limit 500

# HTML- und CSV-Report der Kandidaten erzeugen
py run_spica.py report

# FDR-Korrektur (Benjamini-Hochberg q-Werte) ueber alle aktiven Kandidaten
py run_spica.py fdr

# Evidenz-Score gegen den Review-Referenzdatensatz validieren
py run_spica.py validierung
py run_spica.py validierung --csv referenz_mit_scores.csv
```

Optionen: `--nside`, `--datenbank <pfad>`, `--verbose`.
Unter Linux (Debian-Paket) heißt der Einstieg `spica-cli` statt
`py run_spica.py`, z. B. `spica-cli scan --start 1000 --anzahl 10` oder
`spica-cli status`.

## Tests

Die Kernlogik (Abgleich, Filter, Variabilität, Datenbank, Raster, Rate-Limiter)
ist mit pytest abgedeckt – ohne Netz-Zugriff, in wenigen Sekunden:

```bash
py -m pytest tests/ -v
```

## Icon

Das Icon liegt als **Vektor-Master** in `assets/spica_icon.svg` vor (unendlich
skalierbar) sowie als PNG-Exporte in `assets/spica_icon_{2048,1024,512,256,128,64,32}.png`.
Design: Nachthimmel mit HEALPix-Kachelgitter, Hauptstern mit Beugungsspikes und
Fadenkreuz um eine Anomalie. **Ersteller: CHFDev – Christian Franke** (auch in den
SVG-Metadaten hinterlegt). Die PNGs werden bei Designänderungen neu erzeugt mit:

```bash
py assets/make_icon_png.py
```

## Lizenz

SPICA ist freie Software unter der **GNU General Public License v3** (oder einer
späteren Version) – siehe [`LICENSE`](LICENSE).

Copyright (C) 2026 **CHFDev – Christian Franke**.

Die verwendeten Drittbibliotheken und Datenquellen sind in
[`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md) dokumentiert.

## EXE bauen (Windows)

Der Build erfolgt als **Onedir** über die Spec-Datei `SPICA.spec` (erzeugt
`dist\SPICA\` mit `SPICA.exe` für die GUI und `SPICA-CLI.exe` für die
Kommandozeile, inkl. Versionsinfo aus `version_info.txt`):

```bash
py -m pip install pyinstaller
py -m PyInstaller --noconfirm --clean SPICA.spec
```

Die `--collect-data`-Einträge in der Spec sind wichtig: astroquery liest beim
Import seine `CITATION`-Datei, pyvo beim Import `samp/data/astropy_icon.png` –
ohne diese Einträge stürzt die EXE beim Start ab. **Hinweis:** Ist `pytest`
installiert, benötigt der Build zusätzlich `matplotlib` (sonst scheitert der
astropy-Hook an `pytest.importorskip`).

**Windows-Installer** (Inno Setup 6 erforderlich):

```bash
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
```

Ergebnis: `installer\SPICA-Setup-0.8.0.exe` – installiert das komplette
Onedir-Paket, legt Startmenü-/Desktop-Verknüpfungen an und zeigt die GPL-Lizenz
vor der Installation an. Die Datenbank `data\spica.db` wird beim ersten Start
neben der EXE angelegt.

## Konfiguration

Zentrale Einstellungen in `spica/config.py` (u. a.):

| Einstellung | Default | Bedeutung |
|---|---|---|
| `nside` | 64 | HEALPix-Auflösung (12·nside² Kacheln) |
| `min_detections` | 2 | Qualitätsfilter Pan-STARRS (serverseitig) |
| `kandidaten_max_mag_r` | 22.5 | Helligkeitsgrenze für Kandidaten (`None` = unbegrenzt) |
| `match_radius_arcsec` | 5.0 | Match-Radius gegen Referenzkataloge |
| `katalog_limits` | gaia 20 | Vollständigkeitsgrenze: fehlende Gaia-Treffer darüber zählen nicht als Lücke (SIMBAD/NED sind Bonus-Kataloge) |
| `nutze_allwise` / `nutze_twomass` / `nutze_sdss` | True | Bonus-Kataloge: Treffer verwirft Kandidaten sofort |
| `nutze_catwise` / `nutze_vlass` | False | CatWISE2020 / VLASS: per Default aus (Endpunkte im Test zu langsam/nicht erreichbar), aktivierbar |
| `nutze_erosita` | True | eROSITA DR1 via HEASARC-TAP (nur westliche galaktische Hemisphäre) |
| `extended_schwelle` | 0.05 | Basis-Schwelle PSF−Kron für „ausgedehnt“ (fehlerbewusst angehoben) |
| `farbe_aktiv` + `farbe_gr_*` / `farbe_ri_*` | True, −0.5…2.5 / −0.5…2.0 | Stellares Farbfenster (g−r, r−i) |
| `farbe_promotion_max_mag` | 21.0 | Farb-Promotion zum Kandidaten nur heller als diese Grenze (None = aus) |
| `konflikt_aktiv` | True | Gaia-„Stern“ vs. PS1-„ausgedehnt“ als Konflikt-Flag |
| `variabilitaet_schwelle_mag` / `variabilitaet_min_epochen` | 0.3 / 5 | Variabilitäts-Kriterien (PS1-Epochen) |
| `worker_anzahl` | 4 | Parallele Kachel-Worker (1 = seriell) |
| `anfragen_intervall_sekunden` | 1.0 | Mindestabstand zwischen Anfragen an **denselben Host** (pro Host, verschiedene Archive parallel) |
| `adaptives_rate_limit` / `rate_limit_max_sekunden` | True / 60.0 | Host-Intervall bei Serverfehlern (5xx/Timeout) verdoppeln, bei Erfolg erholen (Deckel) |
| `fehler_backoff_schwelle` / `fehler_backoff_basis_sekunden` | 3 / 3600 | Kacheln ab so vielen Fehlschlägen pausieren; Wartezeit verdoppelt sich pro Fehler (max. 7 Tage) |
| `parallele_katalog_abfragen` | True | Referenzkataloge einer Kachel parallel abfragen |
| `min_galactic_lat` | None | Kacheln mit \|b\| darunter überspringen (Milchstraße; None = aus) |
| `max_dec` | 75.0 | Nördliche Polkappe überspringen (dec darüber; None = aus) |
| `eigenbewegung_korrektur` / `ps1_referenz_epoche` | True / 2014.0 | Gaia-Positionen mit pmra/pmdec auf die PS1-Epoche zurückrechnen (gegen Scheinkandidaten durch schnelle Wanderer) |
| `heller_nachbar_aktiv` / `heller_nachbar_max_mag` / `heller_nachbar_radius_arcsec` | True / 10.0 / 45.0 | Artefakt-Flag „artefakt:heller_nachbar“ bei sehr hellen Nachbarsternen (Spikes/Ghosts) |
| `gaia_tap_kegelsuche_aktiv` | True | Gaia-Abfrage spaltenreduziert via TAP (async); Fallback: astroquery |
| `nutze_gaia_tap_upload` | False | PS1-Positionen per TAP-Upload joinen (anonyme Nutzer: 60-s-Limit, daher aus) |
| `nutze_skybot` / `skybot_radius_arcsec` / `skybot_max_epochen` | True / 10.0 / 8 | SkyBoT-Nachprüfung der Kandidaten zu den PS1-Epochen (Beobachter F51) |
| `nutze_tycho_lokal` / `tycho_pfad` | True / data/tycho2.csv | Lokaler Tycho-2-Katalog als Offline-Bonus-Referenz |
| `nutze_nvss` | True | NVSS-Radioquellen (1,4 GHz) als Bonus-Katalog |
| `nutze_alertstreams` / `alerce_aktiv` / `fink_aktiv` | False / True / True | ZTF Alert-Stream-Check (ALeRCE/Fink), experimentell |
| `max_cutouts_pro_lauf` | 0 | Cutouts pro Kachel während des Scans (0 = aus; Bilder auf Abruf via `cutouts`) |
| `pause_sekunden` | 3.0 | Pause zwischen Kacheln (Server schonen) |
| `simbad_server` | CfA/Harvard, IDIA, Harvard, CDS | Mirror-Reihenfolge für SIMBAD (Failover bei Ausfall/Überlast) |
| `update_check_aktiv` | True | Beim Start automatisch nach neuen Versionen suchen (GitHub) |
| `update_auto_install_aktiv` | True | Dialog: Update herunterladen + automatisch installieren (nur installierte EXE) |
| `backup_bei_start` / `backup_max_anzahl` | True / 10 | Automatisches DB-Backup beim Start mit Rotation |
| `backup_ordner` | data/backups | Ablageort der DB-Backups |
| `match_modus` / `match_lr_schwelle` / `match_positionsfehler_arcsec` | `"radius"` / 1.0 / 1.0 | Abgleichsmethode: fester Radius oder Likelihood-Ratio (Positionsfehler + Quelldichte) |
| `variabilitaet_signifikanz_aktiv` | False | Signifikanztests (χ², Stetson-J, Mahalanobis) zur Variabilitätsprüfung |
| `ps1_infoflag_aktiv` | False | `objInfoFlag` aus PS1 MeanObject mitspeichern |
| `multifilter_min_bander` / `multifilter_hart_verwerfen` / `multifilter_max_pruefung` | 0 / False / 200 | Min. Anzahl PS1-Filter pro Kandidat (0 = aus); hart verwerfen statt flaggen; Netzlast-Deckel pro Kachel |
| `nutze_decals` / `nutze_unwise` / `nutze_gaia_xp` | False | Fremdsurvey-Abgleich (DECaLS / unWISE / Gaia XP via TAP) |
| `observatorium_name` / `observatorium_lat` / `observatorium_lon` / `observatorium_hoehe` | Wendelstein / 47.7153 / 12.0122 / 1838 | Beobachtungsort für die Follow-up-Sichtfenster |
| `followup_limit` / `followup_min_alt_grad` | 50 / 30.0 | Max. Kandidaten im Follow-up-Paket; min. Horizontaltonhöhe |
| `nutze_ml_ranking` / `ml_min_stichprobe` / `ml_contamination` | False / 20 / 0.05 | Optionales IsolationForest-Ranking (benötigt scikit-learn) |
| `fdr_aktiv` / `fdr_alpha` | True / 0.05 | Benjamini-Hochberg-Korrektur der p-Werte auf q-Werte nach jedem Scan; q ≥ alpha gilt als nicht mehr signifikant |
| `locus_schaetzung_aktiv` / `locus_min_sterne` | True / 50 | Datengeschätzter stellarer Lokkus pro HEALPix-Kachel (Median + Sigma-Clipping); Fallback auf Config-Farbfenster |
| `validierung_score_schwelle` | 50.0 | Score-Schwelle für die Validierung gegen den Review-Referenzdatensatz |
| `helles_theme` | False | Helles Farbschema der GUI (auch per Button in der Sidebar umschaltbar) |

## Projektstruktur

```
run_spica.py            Einstiegspunkt (CLI: scan / verify / skybot / aktivitaet / tycho / cutouts / var / report / status / fremdsurveys / followup / mlrank / fdr / validierung / gui)
spica_gui.py            GUI-Einstiegspunkt
SPICA.spec              PyInstaller-Onedir-Build (GUI + CLI, Versionsinfo, Windows)
SPICA-macOS.spec        PyInstaller-Build fuer macOS (SPICA.app + CLI, Apple Silicon)
.github/workflows/      CI: macos-build.yml baut das macOS-DMG auf einem arm64-Runner
version_info.txt        Versionsressource fuer die EXE
installer.iss           Inno-Setup-Skript (Windows-Installer)
conftest.py             pytest-Konfiguration (Projekt-Root)
tests/                  pytest-Testsuite (355 Tests, ohne Netz-Zugriff)
spica/
  config.py             Zentrale Konfiguration
  db.py                 SQLite-Schicht (WAL, Migration, Review, Statistik)
  grid.py               HEALPix-Raster (inkl. galaktischer Breitenfilter)
  crawler.py            Hauptschleife, Parallel-Scan, Verify, SkyBoT/Alerts, Variabilitaet
  crossmatch.py         Positionsabgleich mit Kataloglimits
  filters.py            Morphologie- und Farbfilter
  variability.py        Variabilitaetsanalyse (PS1-Detektionen)
  ratelimit.py          Pro-Host-Rate-Limiter (thread-sicher)
  tapmatch.py           TAP-Upload-Abgleich (SIMBAD vorbereitet, Gaia-Upload opt-in)
  alertstreams.py       ZTF Alert-Stream-Broker (ALeRCE/Fink)
  cutouts.py            PS1-Cutout-Download
  report.py             HTML/CSV-Reports
  exporter.py           Kandidaten-Export als CSV/HTML/XML (46 Spalten)
  onlineinfo.py         SIMBAD/NED/Gaia-Einzelabfrage + Browser-Links
  tns.py                Transient-Name-Server-Check
  aladin.py             Aladin-Lite-Online-URL (verifizierte Parameter)
  update.py             Update-Check via GitHub-Releases
  backup.py             DB-Backup/Rotate/Restore
  evidenz.py            Transparenter, versionierter Evidenz-Score pro Kandidat
  fdr.py                Benjamini-Hochberg-FDR-Korrektur (q-Werte) der Signifikanztests
  locus.py              Datengeschaetzter stellarer Lokkus pro HEALPix-Kachel
  validierung.py        Validierung des Evidenz-Scores gegen den Referenzdatensatz
  signifikanz.py        Signifikanztests (Chi², Stetson-J, Mahalanobis)
  review.py             Review-Protokoll: Checkliste, Audit-Trail, Cohen's Kappa
  followup.py           Follow-up-Pakete: Sichtfenster, Finding Charts, CSV+HTML
  mlranking.py          Optionales IsolationForest-Ranking (scikit-learn)
  katalogversionen.py   Versions-Tracking der verwendeten Kataloge
  gui.py                Grafische Oberflaeche (customtkinter)
  gui_common.py         GUI-Grundlagen (Farben, Konstanten, Helfer)
  gui_frames.py         Wiederverwendbare GUI-Bausteine (FlowFrame, Hilfe, Info)
  gui_schutz.py         Schutz-Patches fuer customtkinter (Scrollbar-Rekursion)
  hilfe.py              Handbuch-Inhalte (14 Kapitel)
  theme.py              Farb-Theme (hell/dunkel) mit WCAG-Kontrastberechnung
  catalogs/
    panstarrs.py        PS1 via MAST (Mean + Detection-Tabellen)
    simbad.py           SIMBAD mit Mirror-Failover
    gaia.py             Gaia DR3: TAP-Kegelsuche (spaltenreduziert) + astroquery-Fallback,
                        Eigenbewegungs-Propagation, Klassifikation
    ned.py              NED via TAP (ADQL)
    irsa.py             AllWISE / 2MASS / CatWISE via IRSA
    sdss.py             SDSS via astroquery (inkl. Spektrum-Abruf)
    tap_catalogs.py     VLASS / eROSITA via TAP (pyvo)
    fremdsurveys.py     DECaLS / unWISE / Gaia XP via TAP (optional)
    skybot.py           SkyBoT (IMCCE): Solar-System-Objekte zu Beobachtungsepochen
    tycho.py            Lokaler Tycho-2-Katalog (HEALPix-Index, Offline-Vorfilter)
    common.py           Spalten-Konvertierungshelfer
assets/
  spica_icon.svg        Vektor-Icon (Master)
  spica_icon_*.png      PNG-Exporte (2048 bis 32 px)
  make_icon_png.py      PNG-Renderer (Pillow)
data/                   Laufzeitdaten (DB, Cutouts, Reports, Log) - nicht im Git
```

## Wichtige Hinweise

- **SIMBAD-Ausfall (Dezember 2026):** Der CDS-Hauptserver ist wegen eines
  Sicherheitsvorfalls offline, die Mirrors sind überlastet. SPICA erkennt das
  automatisch, arbeitet mit Gaia+NED weiter und markiert die SIMBAD-Prüfung
  als offen (`verify --katalog simbad` holt sie später nach).
- **Kandidaten ≠ Entdeckungen:** SIMBAD/NED/Gaia sind bei schwachen Objekten
  unvollständig. Die meisten Kandidaten werden schwache, bislang nicht
  katalogisierte Sterne/Galaxien sein. Die Cutouts dienen der visuellen
  Vorauswahl; echte Neuentdeckungen erfordern Folgebeobachtungen.
- **Pan-STARRS-Fussabdruck:** nur Deklination > −30°; südlichere Kacheln
  werden als `AUSSERHALB` markiert.
- **Höflichkeit:** Pausen und Retry-Backoff sind eingebaut. Die PS1-Bildserver
  bitte nicht mit parallelen Downloads fluten (max. 10 gleichzeitige Threads
  laut STScI – SPICA lädt seriell mit Pause zwischen den Bildern).
- **Gaia ROW_LIMIT:** Bei sehr sternreichen Feldern (Milchstraßenebene) kann
  das Ergebnislimit erreicht werden; solche Kacheln werden als `FEHLER`
  markiert statt ungeprüfte Kandidaten zu speichern. Die spaltenreduzierte
  TAP-Abfrage kürzt anonyme Anfragen bei 50.000 Zeilen (erkannt und wie
  ROW_LIMIT behandelt); mit `min_galactic_lat` lassen sich solche Felder
  von vornherein überspringen.
- **SkyBoT:** antwortet bei sehr kleinen Suchradien und bei Bursts
  unzuverlässig (leere Ergebnisse) — die Nachprüfung läuft deshalb
  rate-limited, Radius nicht unter ~10″ wählen.
- **Alert-Streams (ALeRCE/Fink):** experimentell und per Default aus;
  Broker-APIs sind bewegliche Ziele (Fink war im Test aus dem Zielnetz
  nicht erreichbar).
- **Fehler-Backoff:** Kacheln mit 3+ Fehlschlägen pausieren (1 h, verdoppelnd
  bis max. 7 Tage) und werden in dieser Zeit nicht erneut versucht; Erfolg
  setzt den Zähler zurück. Bei anhaltenden Archive-Störungen (z. B. MAST-504s)
  drosselt das adaptive Rate-Limit den betroffenen Host zusätzlich automatisch.
- **SIMBAD-Mirror:** CDS Straßburg ist seit 12/2026 offline (Sicherheitsvorfall),
  die Mirror sind wechselnd überlastet („TAP service too busy"). Der Client
  registriert konfigurierte Mirror zur Laufzeit bei astroquery, prüft der
  Reihe nach alle Server und wechselt bei Abfragefehlern **sofort** auf den
  nächsten Mirror — pausiert wird erst, wenn alle Mirror erschöpft sind
  (danach 30 min, dann erneuter Probe aller Server). Der **SIMBAD-Button**
  im Kandidatenfenster nutzt für die Websuche (sim-coo-CGI) den
  IDIA-Mirror — die Harvard-Hosts bedienen nur TAP, das Web-CGI hängt dort.
- **PS1-Totalausfall-Erkennung:** Der MAST-Katalog ist zeitweise überlastet
  und beantwortet Abfragen phasenweise mit 500/504. Nach `ps1_ausfall_schwelle`
  (Default 3) **aufeinanderfolgenden** Fehlschlägen pausiert der
  PS1-Client für `ps1_wiederholung_sekunden` (Default 30 min) und der
  Scan **bricht mit klarer Meldung ab**, statt Kachel um Kachel in
  Timeouts zu laufen; laufende Kacheln werden dabei nicht als FEHLER
  markiert. Erfolge setzen den Zähler zurück (bei flappendem Server
  läuft der Scan einfach weiter). Nach der Pause ist ein Neustart
  möglich; fehlgeschlagene Kacheln werden über den Fehler-Backoff
  automatisch nachgeholt. **DR3 existiert auf MAST nicht** — die API
  akzeptiert nur `dr1`/`dr2` (422 enum error), DR2 ist das neueste
  Release.
- **Hilfe-Bereich mit Handbuch:** Eigener Reiter „Hilfe“ in der Sidebar
  mit 14 Kapiteln (Einführung, Erste Schritte, Dashboard, Scan,
  Kandidaten, Katalogabgleich, Online-Info, Variabilität, Export,
  Backup, Updates, Konfiguration, Fehlerbehebung, Wissenschaftliche Prüfung). Links die
  Kapitelliste, rechts der formatierte Handbuch-Text (Titel,
  Abschnittsüberschriften, Aufzählungen); das zuletzt gelesene Kapitel
  bleibt beim Tab-Wechsel erhalten. Die Inhalte liegen GUI-unabhängig
  in `spica/hilfe.py` und sind per Tests auf Struktur, Vollständigkeit
  und gültige Kapitelverweise geprüft.
- **Scan-Vorfilter:** Regions-Filter (PS1-Fussabdruck, galaktische Breite,
  Polkappe) werden schon beim Aufbau der Kachelliste angewendet — gefilterte
  Kacheln werden gebatcht in der DB markiert und nie an Worker dispatcht.
  **`Anzahl` zaehlt dabei Arbeits-Kacheln, nicht rohe IDs:** Der Planer
  laeuft ab der Start-Kachel vorwaerts und ueberspringt erledigte,
  pausierte und gefilterte Kacheln automatisch, bis genug offene Arbeit
  gesammelt ist — der Scan springt so von allein zur naechsten offenen
  Kachel, statt nach einem kurzen ID-Fenster vorzeitig zu enden.
  `Anzahl = 0` (GUI) sammelt alle offenen Kacheln bis zum Himmel-Ende
  (kontinuierlicher Betrieb bis zum Stop).
- **Auto-Update:** Bei neuer Version fragt ein Dialog, ob das Setup
  heruntergeladen und installiert werden soll. Der Download wird per
  SHA256 gegen den Release-Digest verifiziert (ohne Prüfsumme kein
  Download), vorher wird ein DB-Backup erstellt. Ein PowerShell-Helper
  wartet auf das Ende von SPICA, startet das Setup silent (mit
  UAC-Bestätigung) und startet SPICA danach ohne Admin-Rechte neu.
  Abschaltbar über `update_auto_install_aktiv`; im Dev-Betrieb
  (nicht gefroren) erscheint weiterhin nur der Browser-Link.
