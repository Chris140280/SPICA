"""Export der Kandidatenliste als CSV, HTML oder XML.

Alle drei Formate exportieren dieselbe umfassende Spaltenmenge.
Die Funktionen sind reine Transformationen (Mappings -> Datei)
und damit ohne GUI/netz testbar.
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
from datetime import datetime
from pathlib import Path
import xml.etree.ElementTree as ET

# (DB-Schluessel, Spaltenueberschrift) - gemeinsame Spaltenmenge fuer alle Formate
SPALTEN: list[tuple[str, str]] = [
    ("obj_id", "objID"),
    ("ra", "RA"),
    ("dec", "Dec"),
    ("mag_g", "mag_g"),
    ("mag_r", "mag_r"),
    ("mag_i", "mag_i"),
    ("erweitert", "ausgedehnt"),
    ("variabel", "variabel"),
    ("var_std", "var_std"),
    ("grund", "Grund"),
    ("farb_gr", "g-r"),
    ("farb_ri", "r-i"),
    ("sichtungen", "Sichtungen"),
    ("mensch_status", "Status"),
    ("notiz", "Notiz"),
    ("pixel_id", "Kachel"),
    ("verworfen", "verworfen"),
    ("verworfen_grund", "Verwerfungsgrund"),
    ("simbad_geprueft", "SIMBAD_geprueft"),
    ("gaia_geprueft", "Gaia_geprueft"),
    ("ned_geprueft", "NED_geprueft"),
    ("allwise_geprueft", "AllWISE_geprueft"),
    ("twomass_geprueft", "2MASS_geprueft"),
    ("sdss_geprueft", "SDSS_geprueft"),
    ("catwise_geprueft", "CatWISE_geprueft"),
    ("vlass_geprueft", "VLASS_geprueft"),
    ("erosita_geprueft", "eROSITA_geprueft"),
    ("pm_ra", "pm_ra"),
    ("pm_dec", "pm_dec"),
    ("tns_geprueft", "TNS_geprueft"),
    ("tns_name", "TNS_Name"),
    ("cutout_pfad", "Cutout_Pfad"),
    ("online_info", "Online_Info"),
    ("erste_sichtung", "erste_Sichtung"),
    ("letzte_sichtung", "letzte_Sichtung"),
    ("erstellt", "erstellt"),
]


def _wert(row, schluessel: str):
    """Toleranter Zugriff: sqlite3.Row und dict unterstuetzt, fehlend -> None."""
    try:
        if schluessel in row.keys():
            return row[schluessel]
    except (AttributeError, KeyError, IndexError):
        pass
    return None


def export_csv(rows, pfad) -> Path:
    """Schreibt die Kandidaten als CSV (UTF-8, Kopfzeile mit Labeln)."""
    pfad = Path(pfad)
    with open(pfad, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([label for _, label in SPALTEN])
        for row in rows:
            writer.writerow([_wert(row, key) for key, _ in SPALTEN])
    return pfad


def export_xml(rows, pfad) -> Path:
    """Schreibt die Kandidaten als XML (ein <kandidat>-Element je Zeile)."""
    pfad = Path(pfad)
    root = ET.Element("spica")
    liste = ET.SubElement(root, "kandidaten", {"anzahl": str(len(rows))})
    for row in rows:
        elem = ET.SubElement(liste, "kandidat")
        for key, _ in SPALTEN:
            feld = ET.SubElement(elem, key)
            wert = _wert(row, key)
            if wert is not None:
                feld.text = str(wert)
    baum = ET.ElementTree(root)
    ET.indent(baum, space="  ")
    baum.write(pfad, encoding="utf-8", xml_declaration=True)
    return pfad


def export_html(rows, pfad, titel: str = "SPICA Kandidaten") -> Path:
    """Schreibt die Kandidaten als eigenstaendige HTML-Tabelle."""
    pfad = Path(pfad)
    zeitstempel = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    kopf = "".join(f"<th>{html.escape(label)}</th>" for _, label in SPALTEN)
    zeilen = []
    for row in rows:
        zellen = []
        for key, _ in SPALTEN:
            wert = _wert(row, key)
            if wert is None:
                zellen.append("<td></td>")
            else:
                text = html.escape(str(wert)).replace("\n", "<br>")
                zellen.append(f"<td>{text}</td>")
        zeilen.append("<tr>" + "".join(zellen) + "</tr>")

    inhalt = f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<title>{html.escape(titel)}</title>
<style>
body {{ font-family: sans-serif; margin: 1.5em; background: #fafafa; }}
h1 {{ font-size: 1.4em; }}
p.meta {{ color: #666; font-size: 0.9em; }}
table {{ border-collapse: collapse; width: 100%; background: #fff; }}
th, td {{ border: 1px solid #ccc; padding: 4px 6px; text-align: left;
         font-size: 0.82em; vertical-align: top; }}
th {{ background: #e8e8e8; position: sticky; top: 0; }}
tr:nth-child(even) {{ background: #f4f4f4; }}
</style>
</head>
<body>
<h1>{html.escape(titel)}</h1>
<p class="meta">Erstellt: {zeitstempel} &middot; Kandidaten: {len(rows)}</p>
<table>
<thead><tr>{kopf}</tr></thead>
<tbody>
{''.join(zeilen)}
</tbody>
</table>
</body>
</html>"""
    pfad.write_text(inhalt, encoding="utf-8")
    return pfad
