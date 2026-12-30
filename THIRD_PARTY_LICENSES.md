# Third-Party-Lizenzen für SPICA

SPICA (Survey Pipeline for Identifying Celestial Anomalies)
Copyright (C) 2026 CHFDev – Christian Franke
SPICA selbst steht unter der GNU General Public License v3 (siehe `LICENSE`).

SPICA verwendet und bündelt (in der EXE) die folgenden Drittkomponenten.
Alle Drittkomponenten behalten ihre eigenen Lizenzen; die nachfolgenden
Angaben stammen aus den Metadaten der jeweils installierten Paketversionen.

## Direkt verwendete Bibliotheken

| Paket | Version | Lizenz | Quelle |
|---|---|---|---|
| astropy | 8.0.3 | BSD-3-Clause | https://www.astropy.org |
| astroquery | 0.4.12 | BSD-3-Clause | https://github.com/astropy/astroquery |
| astropy-healpix | 2.0.1 | BSD-3-Clause | https://github.com/astropy/astropy-healpix |
| astropy-iers-data | 0.2026.12.21 | BSD-3-Clause | https://github.com/astropy/astropy-iers-data |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://numpy.org |
| pyerfa | 2.0.1.5 | BSD-3-Clause | https://github.com/liberfa/pyerfa |
| PyYAML | 6.0.5 | MIT | https://github.com/yaml/pyyaml |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| tenacity | 9.2.1 | Apache-2.0 | https://github.com/jd/tenacity |
| customtkinter | 6.0.0 | CC0-1.0 (Creative Commons Zero v1.0 Universal) | https://customtkinter.tomschimansky.com |
| pillow | 13.0.0 | MIT-CMU (HPND) | https://python-pillow.org |
| pyvo | 1.10.0 | BSD-3-Clause | https://github.com/astropy/pyvo |
| scipy | 1.18.1 | BSD-3-Clause | https://scipy.org |
| matplotlib | 3.11.2 | PSF-based (matplotlib-Lizenz) | https://matplotlib.org |
| scikit-learn | 1.10.0 | BSD-3-Clause | https://scikit-learn.org |
| pytest | 9.2.0 | MIT | https://pytest.org |

Hinweise: scipy wird von astropy (`match_to_catalog_sky`) zur Laufzeit
benötigt und ist im EXE-Bundle enthalten. matplotlib wird zur Laufzeit für
die Lichtkurven- und Spektrum-Plots benötigt und ist im EXE-Bundle enthalten.
scikit-learn wird nur für das optionale ML-Ranking (`mlrank`,
`nutze_ml_ranking`) benötigt; es ist im Windows-EXE-Bundle enthalten, aber
nicht in `requirements.txt` (und damit nicht im Debian-Wheelhouse) – auf
Systemen ohne scikit-learn meldet `mlrank` einen klaren Hinweis und der
Rest von SPICA läuft uneingeschränkt. pytest wird nur für die Testsuite
verwendet.

## Transitive Abhängigkeiten (mitgebündelt)

| Paket | Version | Lizenz | Quelle |
|---|---|---|---|
| urllib3 | 2.8.1 | MIT | https://urllib3.readthedocs.io |
| idna | 3.22 | BSD-3-Clause | https://github.com/kjd/idna |
| certifi | 2026.11.20 | MPL-2.0 | https://github.com/certifi/python-certifi |
| charset-normalizer | 3.5.3 | MIT | https://github.com/jawah/charset_normalizer |
| darkdetect | 0.8.0 | BSD-3-Clause | https://github.com/albertasquare/darkdetect |
| joblib | 1.6.0 | BSD-3-Clause | https://joblib.readthedocs.io |
| threadpoolctl | 3.8.0 | BSD-3-Clause | https://github.com/joblib/threadpoolctl |
| contourpy | 1.4.0 | BSD-3-Clause | https://contourpy.readthedocs.io |
| cycler | 0.12.1 | BSD-3-Clause | https://github.com/matplotlib/cycler |
| fonttools | 4.69.1 | MIT | https://github.com/fonttools/fonttools |
| kiwisolver | 1.5.1 | BSD-3-Clause | https://github.com/nucleic/kiwi |
| pyparsing | 3.3.4 | MIT | https://github.com/pyparsing/pyparsing |
| python-dateutil | 4.0.0 | BSD-3-Clause | https://github.com/dateutil/dateutil |

## Laufzeitumgebung

| Komponente | Lizenz | Quelle |
|---|---|---|
| Python 3.14 | PSF-2.0 (Python Software Foundation License) | https://docs.python.org/3/license.html |
| Tcl/Tk (tkinter) | Tcl/Tk License | https://www.tcl.tk/software/tcltk/license.html |

## Lizenztexte (Kurzfassungen)

### BSD-3-Clause (astropy, astroquery, astropy-healpix, numpy, pyerfa, pyvo, scipy, scikit-learn, joblib, threadpoolctl, contourpy, cycler, kiwisolver, python-dateutil, idna, darkdetect u. a.)

Copyright (c) des jeweiligen Projekts und seiner Beitragenden.
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice,
   this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.
3. Neither the name of the copyright holder nor the names of its contributors
   may be used to endorse or promote products derived from this software
   without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.

Volltexte: https://opensource.org/license/bsd-3-clause

### MIT (PyYAML, urllib3, charset-normalizer, pyparsing, fonttools)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

Volltext: https://opensource.org/license/mit

### Apache-2.0 (requests, tenacity, packaging)

Volltext: https://www.apache.org/licenses/LICENSE-2.0

### CC0-1.0 (customtkinter)

Creative Commons Zero v1.0 Universal: Der Autor hat auf alle Rechte
verzichtet, soweit rechtlich möglich. Volltext:
https://creativecommons.org/publicdomain/zero/1.0/legalcode

### MIT-CMU / HPND (pillow)

Historical Permission Notice and Disclaimer: Permission to use, copy, modify
and distribute this software and its documentation for any purpose and without
fee is hereby granted, provided that the above copyright notice appears in all
copies and that both that copyright notice and this permission notice appear
in supporting documentation. Volltext: https://github.com/python-pillow/Pillow/blob/main/LICENSE

### MPL-2.0 (certifi)

Mozilla Public License 2.0. Volltext: https://www.mozilla.org/MPL/2.0/

### PSF-2.0 (Python)

Volltext: https://docs.python.org/3/license.html

### PSF-based (matplotlib)

matplotlib verwendet eine eigene, auf der PSF-Lizenz basierende Lizenz
(mit zusätzlichen Bild-/Font-Komponenten unter eigenen Lizenzen, u. a.
BSD-3-Clause und MIT – siehe oben). Volltext:
https://matplotlib.org/stable/users/project/license.html

## Datenquellen und Anerkennung (Acknowledgments)

SPICA greift auf öffentliche astronomische Archive zu. Bei wissenschaftlicher
Nutzung der Daten gelten die Anerkennungspflichten der Betreiber:

- **Pan-STARRS / MAST (STScI)** – Katalogdaten über das Mikulski Archive for
  Space Telescopes. Anerkennung: https://outerspace.stsci.edu/display/PANSTARRS/
- **SIMBAD (CDS, Straßburg)** – astronomische Objektdatenbank.
  Anerkennung: "This research has made use of the SIMBAD database, operated
  at CDS, Strasbourg, France."
- **Gaia DR3 (ESA / DPAC)** – Astrometrie- und Photometriedaten.
  Anerkennung: https://www.cosmos.esa.int/web/gaia/credit-and-copyright
- **NED (NASA/IPAC Extragalactic Database, Caltech)** – extragalaktische
  Objektdaten. Anerkennung: "This research has made use of the NASA/IPAC
  Extragalactic Database (NED), which is funded by the National Aeronautics
  and Space Administration and operated by the California Institute of Technology."

Die Vorschaubilder (Cutouts) stammen vom Pan-STARRS-1-Bildserver
(ps1images.stsci.edu) und unterliegen den Nutzungsbedingungen des STScI.
