"""ZTF Alert-Stream-Broker: ALeRCE und Fink.

Prueft, ob ein Kandidat im aktuellen ZTF-Alert-Stream auftaucht (d. h.
aktuell aktiv ist). ALeRCE bietet eine oeffentliche REST-Kegelsuche
(ra/dec in Grad, radius in Bogensekunden); Fink eine Such-API
(derzeit vom Zielnetz aus nicht immer erreichbar - schlaegt die Abfrage
fehl, wird der Broker fuer diesen Lauf uebersprungen).

Experimentell: Broker-APIs sind bewegliche Ziele, deshalb ist das Feature
per Config default aus (nutze_alertstreams).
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

import logging

import requests

from .config import SpicaConfig

log = logging.getLogger("spica")

ALERCE_URL = "https://api.alerce.online/ztf/v1/objects/"
FINK_URL = "https://fink-portal.org/api/v1/search"


def alerce_kegelsuche(config: SpicaConfig, ra_deg: float, dec_deg: float,
                      radius_arcsec: float) -> tuple[int, bool]:
    """ALeRCE-Kegelsuche. Liefert (anzahl_treffer, ok).

    ok=False bei Netzwerk-/API-Fehler - dann wurde NICHT geprueft.
    """
    try:
        r = requests.get(ALERCE_URL, params={
            "ra": ra_deg, "dec": dec_deg,
            "radius": radius_arcsec, "count": "true", "page_size": 1,
        }, timeout=config.http_timeout_sekunden,
            headers={"User-Agent": "SPICA/0.4"})
        if r.status_code != 200:
            log.warning("ALeRCE: HTTP %d", r.status_code)
            return 0, False
        daten = r.json()
        return _alerce_anzahl(daten), True
    except (requests.RequestException, ValueError) as e:
        log.warning("ALeRCE-Anfrage fehlgeschlagen: %s", str(e)[:120])
        return 0, False


def _alerce_anzahl(daten: dict) -> int:
    """Extrahiert die Trefferzahl aus einer ALeRCE-Antwort (testbar)."""
    if not isinstance(daten, dict):
        return 0
    total = daten.get("total")
    if isinstance(total, int):
        return total
    items = daten.get("items")
    return len(items) if isinstance(items, list) else 0


def fink_kegelsuche(config: SpicaConfig, ra_deg: float, dec_deg: float,
                    radius_arcsec: float) -> tuple[int, bool]:
    """Fink-Kegelsuche. Liefert (anzahl_treffer, ok)."""
    try:
        r = requests.post(FINK_URL, json={
            "ra": ra_deg, "dec": dec_deg,
            "radius": radius_arcsec, "units": "arcsec",
            "output-format": "json",
        }, timeout=config.http_timeout_sekunden,
            headers={"User-Agent": "SPICA/0.4"})
        if r.status_code != 200:
            log.warning("Fink: HTTP %d", r.status_code)
            return 0, False
        return _fink_anzahl(r.json()), True
    except (requests.RequestException, ValueError) as e:
        log.warning("Fink-Anfrage fehlgeschlagen: %s", str(e)[:120])
        return 0, False


def _fink_anzahl(daten) -> int:
    """Extrahiert die Trefferzahl aus einer Fink-Antwort (testbar).

    Fink liefert je nach Endpoint ein JSON-Array von Objekten oder ein
    Objekt mit 'res'/'data'-Liste."""
    if isinstance(daten, list):
        return len(daten)
    if isinstance(daten, dict):
        for schluessel in ("res", "data", "results", "objects"):
            wert = daten.get(schluessel)
            if isinstance(wert, list):
                return len(wert)
    return 0


def aktivitaet_pruefen(config: SpicaConfig, ra_deg: float, dec_deg: float) -> dict:
    """Prueft einen Kandidaten gegen die aktivierten Broker.

    Liefert ein Dict:
      aktiv   - True, wenn mindestens ein Broker Treffer meldet
      ok      - True, wenn mindestens ein Broker erfolgreich abgefragt wurde
      info    - lesbarer Ergebnis-Text
      treffer - {broker: anzahl}
    """
    cfg = config
    radius = cfg.alert_radius_arcsec
    treffer: dict[str, int] = {}
    ok_any = False

    if cfg.alerce_aktiv:
        n, ok = alerce_kegelsuche(cfg, ra_deg, dec_deg, radius)
        if ok:
            ok_any = True
            treffer["ALeRCE"] = n
    if cfg.fink_aktiv:
        n, ok = fink_kegelsuche(cfg, ra_deg, dec_deg, radius)
        if ok:
            ok_any = True
            treffer["Fink"] = n

    aktiv = any(n > 0 for n in treffer.values())
    if not ok_any:
        info = "Alert-Broker nicht erreichbar"
    elif aktiv:
        info = "Aktiv in " + ", ".join(
            f"{b} ({n})" for b, n in treffer.items() if n > 0)
    else:
        info = "Kein Alert-Treffer (" + ", ".join(
            f"{b}: 0" for b in treffer) + ")"
    return {"aktiv": aktiv, "ok": ok_any, "info": info, "treffer": treffer}