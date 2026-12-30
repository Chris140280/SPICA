"""Follow-up-Paket: priorisierte Beobachtungsliste fuer Folgebeobachtungen.

Fuer die wissenschaftlich interessanten Kandidaten (sortiert nach
Evidenz-Score) wird ein Paket erzeugt:
- CSV + HTML mit Koordinaten, Helligkeiten, Score, Gruenden und
  Sichtbarkeitsfenster am konfigurierten Observatorium
  (max. Hoehe ueber den Horizont, Stunden ueber der Mindesthoehe,
  Mondabstand zur besten Zeit)
- Finding Charts: vorhandene Cutouts werden in den Paketordner kopiert

Die Sichtbarkeitsberechnung nutzt astropy (AltAz, eingebaute
Ephemeriden) und ist vollstaendig offline faehig
(IERS-Auto-Download wird deaktiviert).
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

import csv
import html
import shutil
from pathlib import Path

import numpy as np
import astropy.units as u
from astropy.coordinates import AltAz, EarthLocation, SkyCoord, get_body
from astropy.time import Time
from astropy.utils import iers

from .evidenz import bewerte, EVIDENZ_VERSION

# Offline-Betrieb: keine IERS-Tabellen aus dem Netz nachladen
iers.conf.auto_download = False


def sichtfenster(ra_deg: float, dec_deg: float, config,
                 datum=None) -> dict:
    """Sichtbarkeitsfenster eines Objekts am konfigurierten Observatorium.

    Sampling: 25 Stunden ab 12:00 UTC des Datums in 2-h-Schritten.
    Liefert max. Horizonthoehe, Stunden ueber der Mindesthoehe
    (config.followup_min_alt_grad), Mondabstand und beste Zeit (UTC).
    `datum` als Time, "YYYY-MM-DD"-String oder None (heute).
    """
    if datum is None:
        datum = Time.now()
    elif isinstance(datum, str):
        datum = Time(datum, scale="utc")
    ort = EarthLocation(lat=config.observatorium_lat * u.deg,
                        lon=config.observatorium_lon * u.deg,
                        height=config.observatorium_hoehe * u.m)
    start = Time(datum.strftime("%Y-%m-%d") + " 12:00:00", scale="utc")
    zeiten = start + np.arange(0, 26, 2) * u.hour
    coord = SkyCoord(ra=ra_deg * u.deg, dec=dec_deg * u.deg, frame="icrs")
    altaz = coord.transform_to(AltAz(obstime=zeiten, location=ort))
    alt = altaz.alt.to_value(u.deg)
    if not np.any(np.isfinite(alt)):
        return {"max_alt_grad": float("nan"), "stunden_ueber_mindesthoehe": 0,
                "mond_abstand_grad": float("nan"), "beste_zeit_utc": ""}
    max_alt = float(np.nanmax(alt))
    schritt_stunden = 2
    stunden = int((alt >= config.followup_min_alt_grad).sum()) * schritt_stunden
    best_idx = int(np.nanargmax(alt))
    mond = get_body("moon", zeiten[best_idx], location=ort)
    mond_abstand = float(coord.separation(mond).to_value(u.deg))
    return {
        "max_alt_grad": round(max_alt, 1),
        "stunden_ueber_mindesthoehe": stunden,
        "mond_abstand_grad": round(mond_abstand, 1),
        "beste_zeit_utc": zeiten[best_idx].strftime("%Y-%m-%d %H:%M"),
    }


def followup_paket(db, config, ordner, limit: int | None = None,
                   datum=None) -> dict:
    """Erzeugt das Follow-up-Paket (CSV + HTML + Finding Charts).

    Kandidaten werden nach Evidenz-Score absteigend sortiert und auf
    `limit` (Default: config.followup_limit) begrenzt. Liefert eine
    Statistik {n, csv, html, ordner, observatorium, evidenz_version}.
    """
    if limit is None:
        limit = config.followup_limit
    rows = db.alle_kandidaten(nur_aktive=True)
    bewertet = sorted(((bewerte(row, config)[0], row) for row in rows),
                      key=lambda t: -t[0])
    auswahl = bewertet[:limit]

    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    charts_ordner = ordner / "findingcharts"
    charts_ordner.mkdir(exist_ok=True)

    zeilen = []
    for score, row in auswahl:
        fenster = sichtfenster(row["ra"], row["dec"], config, datum)
        chart_pfad = ""
        cutout = row["cutout_pfad"] if "cutout_pfad" in row.keys() else None
        if cutout and Path(cutout).exists():
            ziel = charts_ordner / f"{row['obj_id']}.png"
            try:
                shutil.copyfile(cutout, ziel)
                chart_pfad = str(ziel)
            except OSError:
                pass
        mag = row["mag_r"] if row["mag_r"] is not None else (
            row["mag_g"] if row["mag_g"] is not None else row["mag_i"])
        zeilen.append({
            "obj_id": row["obj_id"],
            "ra": row["ra"],
            "dec": row["dec"],
            "mag": mag,
            "evidenz_score": score,
            "grund": row["grund"] or "",
            "mensch_status": row["mensch_status"] or "offen",
            "kachel": row["pixel_id"],
            "max_alt_grad": fenster["max_alt_grad"],
            "stunden_ueber_mindesthoehe": fenster["stunden_ueber_mindesthoehe"],
            "mond_abstand_grad": fenster["mond_abstand_grad"],
            "beste_zeit_utc": fenster["beste_zeit_utc"],
            "finding_chart": chart_pfad,
        })

    spalten = ["obj_id", "ra", "dec", "mag", "evidenz_score", "grund",
               "mensch_status", "kachel", "max_alt_grad",
               "stunden_ueber_mindesthoehe", "mond_abstand_grad",
               "beste_zeit_utc", "finding_chart"]
    csv_pfad = ordner / "followup.csv"
    with open(csv_pfad, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=spalten)
        writer.writeheader()
        writer.writerows(zeilen)

    html_pfad = ordner / "followup.html"
    kopf = "".join(f"<th>{html.escape(s)}</th>" for s in spalten)
    with open(html_pfad, "w", encoding="utf-8") as f:
        f.write(f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<title>SPICA Follow-up-Paket</title>
<style>
body {{ font-family: sans-serif; margin: 1.5em; background: #fafafa; }}
table {{ border-collapse: collapse; width: 100%; background: #fff; }}
th, td {{ border: 1px solid #ccc; padding: 4px 6px; font-size: 0.85em;
         text-align: left; vertical-align: top; }}
th {{ background: #e8e8e8; }}
tr:nth-child(even) {{ background: #f4f4f4; }}
</style></head><body>
<h1>SPICA Follow-up-Paket</h1>
<p>Observatorium: {html.escape(config.observatorium_name)} &middot;
Kandidaten: {len(zeilen)} &middot; Evidenz-Definition v{EVIDENZ_VERSION}</p>
<table><thead><tr>{kopf}</tr></thead><tbody>
""")
        for z in zeilen:
            f.write("<tr>" + "".join(
                f"<td>{html.escape(str(z[s]))}</td>" for s in spalten)
                + "</tr>\n")
        f.write("</tbody></table></body></html>")

    return {
        "n": len(zeilen),
        "csv": str(csv_pfad),
        "html": str(html_pfad),
        "ordner": str(ordner),
        "observatorium": config.observatorium_name,
        "evidenz_version": EVIDENZ_VERSION,
    }
