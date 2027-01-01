"""Export der Kandidatenliste als CSV, HTML oder XML.

Alle drei Formate exportieren dieselbe umfassende Spaltenmenge.
Die Funktionen sind reine Transformationen (Mappings -> Datei)
und damit ohne GUI/netz testbar. Bei großen Listen kann der Export
ueber `export_pro_kachel` in eine Datei pro HEALPix-Kachel aufgeteilt
werden (plus index.csv als Uebersicht).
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

from .evidenz import annotiere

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
    ("var_chi2", "var_chi2"),
    ("var_stetson", "var_stetson"),
    ("var_p", "var_p"),
    ("var_q", "var_q_FDR"),
    ("farb_d", "Farb_Distanz_Sigma"),
    ("farb_p", "Farb_p"),
    ("farb_q", "Farb_q_FDR"),
    ("evidenz_score", "Evidenz_Score"),
    ("evidenz_version", "Evidenz_Version"),
    ("evidenz_details", "Evidenz_Details"),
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
    rows = annotiere(rows)
    with open(pfad, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([label for _, label in SPALTEN])
        for row in rows:
            writer.writerow([_wert(row, key) for key, _ in SPALTEN])
    return pfad


def export_xml(rows, pfad) -> Path:
    """Schreibt die Kandidaten als XML (ein <kandidat>-Element je Zeile)."""
    pfad = Path(pfad)
    rows = annotiere(rows)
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
    """Schreibt die Kandidaten als eigenstaendige HTML-Tabelle.

    Schreiben erfolgt zeilenweise (Streaming), damit auch sehr grosse
    Listen nicht als ein einzelner String im Speicher landen.
    """
    pfad = Path(pfad)
    rows = annotiere(rows)
    zeitstempel = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    kopf = "".join(f"<th>{html.escape(label)}</th>" for _, label in SPALTEN)

    with open(pfad, "w", encoding="utf-8") as f:
        f.write(f"""<!DOCTYPE html>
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
""")
        for row in rows:
            zellen = []
            for key, _ in SPALTEN:
                wert = _wert(row, key)
                if wert is None:
                    zellen.append("<td></td>")
                else:
                    text = html.escape(str(wert)).replace("\n", "<br>")
                    zellen.append(f"<td>{text}</td>")
            f.write("<tr>" + "".join(zellen) + "</tr>\n")
        f.write("""</tbody>
</table>
</body>
</html>""")
    return pfad


def gruppiere_nach_kachel(rows) -> dict:
    """Gruppiert Kandidaten nach pixel_id (HEALPix-Kachel).

    Zeilen ohne Kachel-Angabe landen unter dem Schluessel None.
    """
    gruppen: dict = {}
    for row in rows:
        kachel = _wert(row, "pixel_id")
        gruppen.setdefault(kachel, []).append(row)
    return gruppen


def export_pro_kachel(rows, ordner, format_name: str) -> list[Path]:
    """Exportiert die Kandidaten in eine Datei pro Kachel in `ordner`.

    Dateinamen: kachel_<pixel_id>.<ext> (Zeilen ohne Kachel: ohne_kachel.<ext>).
    Zusaetzlich wird eine index.csv (Kachel, Anzahl, Datei) geschrieben.
    Liefert die Liste aller geschriebenen Dateien (inkl. Index).
    """
    fmt = format_name.lower()
    funktion = {"csv": export_csv, "html": export_html, "xml": export_xml}[fmt]
    ext = {"csv": ".csv", "html": ".html", "xml": ".xml"}[fmt]

    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)

    gruppen = gruppiere_nach_kachel(rows)
    dateien: list[Path] = []
    index_zeilen: list[tuple] = []
    # numerische Kacheln zuerst (aufsteigend), ohne_Kachel zuletzt
    for kachel in sorted(gruppen, key=lambda k: (k is None, k)):
        gruppe = gruppen[kachel]
        if kachel is None:
            name = f"ohne_kachel{ext}"
            titel_kachel = "ohne Kachel"
        else:
            name = f"kachel_{kachel}{ext}"
            titel_kachel = str(kachel)
        pfad = ordner / name
        if fmt == "html":
            funktion(gruppe, pfad, titel=f"SPICA Kandidaten - Kachel {titel_kachel}")
        else:
            funktion(gruppe, pfad)
        dateien.append(pfad)
        index_zeilen.append((kachel if kachel is not None else "",
                             len(gruppe), name))

    index_pfad = ordner / "index.csv"
    with open(index_pfad, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Kachel", "Anzahl", "Datei"])
        writer.writerows(index_zeilen)
    dateien.append(index_pfad)
    return dateien
