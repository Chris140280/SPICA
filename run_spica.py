"""SPICA - Survey Pipeline for Identifying Celestial Anomalies

Einstiegspunkt mit Kommandozeile:

  py run_spica.py scan --start 1000 --anzahl 10     # 10 Kacheln ab ID 1000 scannen
  py run_spica.py scan --start 0 --anzahl 50 --worker 4 --nside 64
  py run_spica.py verify --katalog simbad            # offene SIMBAD-Abgleiche nachholen
  py run_spica.py skybot --limit 200                 # Kandidaten gegen SkyBoT (Asteroiden) pruefen
  py run_spica.py aktivitaet --limit 200             # Kandidaten gegen ZTF Alert-Streams pruefen
  py run_spica.py tycho --download                   # lokalen Tycho-2-Katalog nachladen
  py run_spica.py cutouts --limit 20                 # Vorschaubilder fuer Top-20-Kandidaten
  py run_spica.py var --id 42                        # Variabilitaet eines Kandidaten pruefen
  py run_spica.py report                             # HTML/CSV-Report erzeugen
  py run_spica.py fdr                                # FDR-q-Werte aktualisieren
  py run_spica.py validierung [--csv pfad]           # Validierung gegen Review-Labels
  py run_spica.py status                             # Statistik der Datenbank anzeigen
  py run_spica.py gui                                # grafische Oberflaeche (oder: py spica_gui.py)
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

import argparse
import logging
import sys

from spica.config import SpicaConfig
from spica.crawler import Crawler
from spica.db import Datenbank
from spica.report import erstelle_report
from spica.gui import richtung_logging_ein


def main():
    parser = argparse.ArgumentParser(
        prog="spica",
        description="SPICA - Survey Pipeline for Identifying Celestial Anomalies",
    )
    parser.add_argument("--nside", type=int, default=None,
                        help="HEALPix nside (Default: 64)")
    parser.add_argument("--datenbank", type=str, default=None,
                        help="Pfad zur SQLite-Datenbank (Default: data/spica.db)")
    parser.add_argument("--verbose", action="store_true", help="DEBUG-Ausgaben")

    sub = parser.add_subparsers(dest="befehl", required=True)

    p_scan = sub.add_parser("scan", help="Kacheln scannen")
    p_scan.add_argument("--start", type=int, default=0, help="erste Kachel-ID")
    p_scan.add_argument("--anzahl", type=int, default=None,
                        help="Anzahl Kacheln (Default: alle ab start)")
    p_scan.add_argument("--worker", type=int, default=None,
                        help="parallele Worker (Default: config, 1 = seriell)")

    p_verify = sub.add_parser("verify", help="Offene Katalog-Abgleiche nachholen")
    p_verify.add_argument("--katalog", choices=["simbad", "gaia", "ned",
                                                "allwise", "twomass", "sdss"],
                          default="simbad")
    p_verify.add_argument("--limit", type=int, default=500)

    p_cutouts = sub.add_parser("cutouts",
                               help="Vorschaubilder fuer eine Shortlist laden")
    p_cutouts.add_argument("--limit", type=int, default=20,
                           help="Anzahl hellster Kandidaten (Default: 20)")

    p_var = sub.add_parser("var", help="Variabilitaet eines Kandidaten pruefen")
    p_var.add_argument("--id", type=int, required=True, help="Kandidaten-ID aus der DB")

    p_skybot = sub.add_parser("skybot",
                              help="Kandidaten gegen SkyBoT (Asteroiden/Kometen) pruefen")
    p_skybot.add_argument("--limit", type=int, default=500)

    p_alerts = sub.add_parser("aktivitaet",
                              help="Kandidaten gegen ZTF Alert-Streams (ALeRCE/Fink) pruefen")
    p_alerts.add_argument("--limit", type=int, default=500)

    p_fremd = sub.add_parser("fremdsurveys",
                             help="Kandidaten gegen aktivierte Fremdsurveys pruefen")
    p_fremd.add_argument("--limit", type=int, default=500)

    p_follow = sub.add_parser("followup",
                              help="Follow-up-Paket (Beobachtungsliste) erzeugen")
    p_follow.add_argument("--limit", type=int, default=None)
    p_follow.add_argument("--ordner", type=str, default=None)
    p_follow.add_argument("--datum", type=str, default=None,
                          help="YYYY-MM-DD (Default: heute)")

    sub.add_parser("mlrank",
                   help="Optionales ML-Ranking (Isolation Forest) anzeigen")

    sub.add_parser("fdr",
                   help="FDR-q-Werte (Multiple-Testing-Korrektur) aktualisieren")

    p_val = sub.add_parser("validierung",
                           help="Validierung gegen den annotierten Referenzdatensatz")
    p_val.add_argument("--schwelle", type=float, default=None,
                       help="Score-Schwelle (Default: config.validierung_score_schwelle)")
    p_val.add_argument("--csv", type=str, default=None,
                       help="Referenzdatensatz mit Scores als CSV exportieren")

    p_tycho = sub.add_parser("tycho", help="Lokalen Tycho-2-Katalog verwalten")
    p_tycho.add_argument("--download", action="store_true",
                         help="Katalog einmalig via Vizier herunterladen")

    sub.add_parser("report", help="HTML/CSV-Report erzeugen")
    sub.add_parser("status", help="Datenbank-Statistik anzeigen")
    sub.add_parser("gui", help="Grafische Oberflaeche starten")

    args = parser.parse_args()

    config = SpicaConfig()
    if args.nside is not None:
        config.nside = args.nside
    if args.datenbank is not None:
        config.datenbank_pfad = args.datenbank

    richtung_logging_ein(config)
    logging.getLogger("spica").setLevel(
        logging.DEBUG if args.verbose else logging.INFO)

    if args.befehl == "gui":
        from spica.gui import main as gui_main
        gui_main()
        return

    if args.befehl == "status":
        db = Datenbank(config.datenbank_pfad)
        for schluessel, wert in db.statistik().items():
            print(f"{schluessel:32s} {wert}")
        versionen = db.katalog_versionen()
        if versionen:
            print("\nKatalog-Versionen (Reproduzierbarkeit):")
            for katalog, (version, zeit) in sorted(versionen.items()):
                print(f"  {katalog:12s} {version}  (abgerufen: {zeit})")
        db.close()
        return

    if args.befehl == "report":
        db = Datenbank(config.datenbank_pfad)
        pfad = erstelle_report(config, db)
        db.close()
        print(f"Report geschrieben: {pfad}")
        return

    if args.befehl == "fdr":
        from spica.fdr import q_werte_aktualisieren
        db = Datenbank(config.datenbank_pfad)
        stats = q_werte_aktualisieren(db, config)
        db.close()
        if not stats["aktiv"]:
            print("FDR-Korrektur ist deaktiviert (config.fdr_aktiv=False).")
        else:
            print(f"FDR-Korrektur nach Benjamini-Hochberg (alpha={config.fdr_alpha:g}):")
            print(f"  Farb-Tests:     {stats['farb_n']:5d} p-Werte, "
                  f"{stats['farb_signifikant']:5d} signifikant (q < alpha)")
            print(f"  Variabilitaet:  {stats['var_n']:5d} p-Werte, "
                  f"{stats['var_signifikant']:5d} signifikant (q < alpha)")
        return

    if args.befehl == "validierung":
        import math
        from spica.validierung import (validierung_bericht, referenzdatensatz,
                                       referenz_csv)
        db = Datenbank(config.datenbank_pfad)
        bericht = validierung_bericht(db, config, schwelle=args.schwelle)

        def fmt(wert):
            return "n/a" if not math.isfinite(wert) else f"{wert:.3f}"

        print(f"Validierung gegen den annotierten Referenzdatensatz "
              f"(Score-Schwelle={bericht['schwelle']:g}):")
        print(f"  Annotierte Kandidaten: {bericht['n_gesamt']} "
              f"({bericht['n_positiv']} interessant, "
              f"{bericht['n_negativ']} verworfen)")
        if bericht["n_gesamt"] == 0:
            print("  Keine annotierten Kandidaten - bitte zuerst Kandidaten "
                  "im Review als 'interessant' oder 'verworfen' bewerten.")
        else:
            print(f"  Konfusionsmatrix: TP={bericht['tp']} FN={bericht['fn']} "
                  f"FP={bericht['fp']} TN={bericht['tn']}")
            print(f"  Sensitivitaet (Recall): {fmt(bericht['sensitivitaet'])}")
            print(f"  Spezifitaet:            {fmt(bericht['spezifizitaet'])}")
            print(f"  Precision:              {fmt(bericht['precision'])}")
            print(f"  F1:                     {fmt(bericht['f1'])}")
            print(f"  ROC-AUC (ueber alle Schwellen): {fmt(bericht['roc_auc'])}")
            print(f"  Hinweis: {bericht['hinweis']}")
        if args.csv:
            rows = referenzdatensatz(db)
            pfad = referenz_csv(rows, args.csv, config)
            print(f"Referenzdatensatz exportiert: {pfad} ({len(rows)} Zeilen)")
        db.close()
        return

    if args.befehl == "tycho":
        from spica.catalogs.tycho import TychoKatalog
        tycho = TychoKatalog(config)
        if args.download:
            ok = tycho.download()
            print("Download:", "OK" if ok else "fehlgeschlagen")
        verfuegbar = tycho.verfuegbar()
        print(f"Tycho-2 lokal: {'verfuegbar' if verfuegbar else 'nicht verfuegbar'}"
              f" ({config.tycho_pfad})")
        return

    crawler = Crawler(config)
    try:
        if args.befehl == "scan":
            worker = args.worker or config.worker_anzahl
            print(f"SPICA Scan: nside={config.nside}, Kacheln ab {args.start}"
                  + (f", max {args.anzahl}" if args.anzahl else ", alle")
                  + f", Worker={worker}")
            print(f"Suchradius pro Kachel: {crawler.raster.suchradius.value:.3f} deg")
            crawler.scan_parallel(start=args.start, anzahl=args.anzahl,
                                  worker_anzahl=worker)
        elif args.befehl == "verify":
            crawler.verify(katalog=args.katalog, limit=args.limit)
        elif args.befehl == "cutouts":
            erfolg = crawler.cutouts_fuer_shortlist(limit=args.limit)
            print(f"Cutouts gespeichert: {erfolg}")
        elif args.befehl == "var":
            ergebnis = crawler.pruefe_variabilitaet(args.id)
            print(f"Kandidat {args.id}: "
                  f"{'VARIABEL' if ergebnis.get('variabel') else 'nicht variabel'} "
                  f"(max std={ergebnis.get('max_std', 0):.2f} mag, "
                  f"{ergebnis.get('n_epochen', 0)} Epochen)")
            for band, d in ergebnis.get("baender", {}).items():
                print(f"  {band}: n={d['n']} std={d['std']:.3f} "
                      f"min={d['min']:.2f} max={d['max']:.2f}")
        elif args.befehl == "skybot":
            crawler.verify_skybot(limit=args.limit)
        elif args.befehl == "aktivitaet":
            crawler.verify_alerts(limit=args.limit)
        elif args.befehl == "fremdsurveys":
            stats = crawler.verify_fremdsurveys(limit=args.limit)
            print(f"Fremdsurveys: {stats}")
        elif args.befehl == "followup":
            from pathlib import Path
            from spica.followup import followup_paket
            ordner = args.ordner or str(
                Path(config.report_ordner) / "followup")
            ergebnis = followup_paket(crawler.db, config, ordner,
                                     limit=args.limit, datum=args.datum)
            print(f"Follow-up-Paket: {ergebnis}")
        elif args.befehl == "mlrank":
            from spica.evidenz import bewerte
            from spica.mlranking import ml_verfuegbar, ranke_kandidaten
            if not ml_verfuegbar():
                print("scikit-learn nicht installiert - ML-Ranking nicht "
                      "verfuegbar (optionale Abhaengigkeit).")
            elif not config.nutze_ml_ranking:
                print("ML-Ranking ist deaktiviert (config.nutze_ml_ranking).")
            else:
                rows = crawler.db.alle_kandidaten(nur_aktive=True)
                scores = ranke_kandidaten(rows, config)
                if not scores:
                    print(f"Zu wenige Kandidaten fuer ein Training "
                          f"(min. {config.ml_min_stichprobe}).")
                else:
                    print("ML-Ranking (Isolation Forest, hoeher = anomaler):")
                    for oid, s in sorted(scores.items(),
                                         key=lambda t: -t[1])[:20]:
                        row = next(r for r in rows if r["obj_id"] == oid)
                        print(f"  {oid:12s} ml={s:+.3f} "
                              f"evidenz={bewerte(row, config)[0]:.0f}")
    finally:
        crawler.db.close()

    print("Fertig. Statistik:")
    db = Datenbank(config.datenbank_pfad)
    for schluessel, wert in db.statistik().items():
        print(f"  {schluessel:32s} {wert}")
    db.close()


if __name__ == "__main__":
    sys.exit(main())
