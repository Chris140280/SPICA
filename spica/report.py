"""Report-Generator: HTML-Uebersicht und CSV der Kandidaten."""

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
from datetime import datetime
from pathlib import Path

from .config import SpicaConfig
from .db import Datenbank


def _mag_text(wert) -> str:
    return f"{wert:.2f}" if wert is not None else "-"


def erstelle_report(config: SpicaConfig, db: Datenbank, max_eintraege: int = 500) -> Path:
    """Schreibt einen HTML-Report und eine CSV-Datei in den Report-Ordner."""
    ordner = Path(config.report_ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    zeitstempel = datetime.now().strftime("%Y%m%d_%H%M%S")

    kandidaten = db.alle_kandidaten(nur_aktive=True)[:max_eintraege]
    statistik = db.statistik()

    # --- CSV ---
    csv_pfad = ordner / f"spica_kandidaten_{zeitstempel}.csv"
    with open(csv_pfad, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["obj_id", "ra", "dec", "mag_g", "mag_r", "mag_i",
                         "erweitert", "grund", "farb_gr", "farb_ri",
                         "variabel", "var_std", "sichtungen",
                         "mensch_status", "notiz", "pixel_id",
                         "simbad_geprueft", "gaia_geprueft", "ned_geprueft",
                         "allwise_geprueft", "twomass_geprueft", "sdss_geprueft",
                         "cutout_pfad", "erstellt"])
        for k in kandidaten:
            writer.writerow([k["obj_id"], k["ra"], k["dec"], k["mag_g"], k["mag_r"],
                             k["mag_i"], k["erweitert"], k["grund"],
                             k["farb_gr"], k["farb_ri"],
                             k["variabel"], k["var_std"], k["sichtungen"],
                             k["mensch_status"], k["notiz"], k["pixel_id"],
                             k["simbad_geprueft"], k["gaia_geprueft"],
                             k["ned_geprueft"], k["allwise_geprueft"],
                             k["twomass_geprueft"], k["sdss_geprueft"],
                             k["cutout_pfad"] or "", k["erstellt"]])

    # --- HTML ---
    html_pfad = ordner / f"spica_report_{zeitstempel}.html"
    zeilen = []
    for k in kandidaten:
        cutout = ""
        if k["cutout_pfad"]:
            # Relativer Pfad vom Report-Ordner zum Cutout
            try:
                rel = Path(k["cutout_pfad"]).resolve().relative_to(Path.cwd().resolve())
                cutout = f'<a href="../{rel}"><img src="../{rel}" width="120" alt="Cutout"></a>'
            except ValueError:
                cutout = f'<img src="{html.escape(k["cutout_pfad"])}" width="120" alt="Cutout">'

        pruefung = []
        pruefung.append("SIMBAD" if k["simbad_geprueft"] else "SIMBAD offen")
        pruefung.append("Gaia" if k["gaia_geprueft"] else "Gaia offen")
        pruefung.append("NED" if k["ned_geprueft"] else "NED offen")

        zeilen.append(f"""<tr>
<td>{html.escape(str(k['obj_id']))}</td>
<td>{k['ra']:.5f}</td><td>{k['dec']:.5f}</td>
<td>{_mag_text(k['mag_g'])}</td><td>{_mag_text(k['mag_r'])}</td><td>{_mag_text(k['mag_i'])}</td>
<td>{'ja' if k['erweitert'] else 'nein'}</td>
<td>{html.escape(k['grund'] or '')}</td>
<td>{'ja' if k['variabel'] else 'nein'}</td>
<td>{k['sichtungen']}</td>
<td>{html.escape(k['mensch_status'] or 'offen')}</td>
<td>{k['pixel_id']}</td>
<td>{', '.join(pruefung)}</td>
<td>{cutout}</td>
</tr>""")

    html_inhalt = f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<title>SPICA Report {zeitstempel}</title>
<style>
body {{ font-family: sans-serif; margin: 2em; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border: 1px solid #ccc; padding: 6px 8px; text-align: left; font-size: 0.9em; }}
th {{ background: #eee; }}
img {{ display: block; }}
.statistik span {{ display: inline-block; margin-right: 1.5em; }}
</style>
</head>
<body>
<h1>SPICA - Survey Pipeline for Identifying Celestial Anomalies</h1>
<p>Erstellt: {zeitstempel} &middot; Kandidaten (aktiv): {len(kandidaten)}</p>
<p class="statistik">
<span>Kacheln gesamt: {statistik['kacheln_gesamt']}</span>
<span>fertig: {statistik['kacheln_fertig']}</span>
<span>Fehler: {statistik['kacheln_fehler']}</span>
<span>ausserhalb PS1: {statistik['kacheln_ausserhalb']}</span>
<span>Kandidaten aktiv: {statistik['kandidaten_aktiv']}</span>
<span>davon interessant: {statistik['kandidaten_interessant']}</span>
<span>davon variabel: {statistik['kandidaten_variabel']}</span>
<span>verworfen: {statistik['kandidaten_verworfen']}</span>
<span>SIMBAD-Nachpruefung offen: {statistik['simbad_nachpruefung_offen']}</span>
</p>
<table>
<tr><th>objID</th><th>RA</th><th>Dec</th><th>g</th><th>r</th><th>i</th>
<th>ausgedehnt</th><th>Grund</th><th>variabel</th><th>Sichtungen</th>
<th>Status</th><th>Kachel</th><th>Abgleich</th><th>Cutout</th></tr>
{''.join(zeilen)}
</table>
</body>
</html>"""

    html_pfad.write_text(html_inhalt, encoding="utf-8")
    return html_pfad
