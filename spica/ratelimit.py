"""Ratenbegrenzer fuer Netzwerk-Anfragen (thread-sicher).

Ueber alle Worker-Threads hinweg wird ein minimaler Abstand zwischen je
zwei ausgehenden Anfragen erzwungen - so schonen parallele Crawler die
Archive trotzdem.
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

import threading
import time


class RateLimiter:
    def __init__(self, intervall_sekunden: float):
        self.intervall = max(0.0, intervall_sekunden)
        self._lock = threading.Lock()
        self._letzte_anfrage = 0.0

    def warte(self):
        """Blockiert, bis der naechste Anfrage-Slot frei ist."""
        with self._lock:
            jetzt = time.monotonic()
            warten = self._letzte_anfrage + self.intervall - jetzt
            if warten > 0:
                time.sleep(warten)
            self._letzte_anfrage = time.monotonic()


class RateLimiterPool:
    """Pro-Host-Ratenbegrenzer (thread-sicher).

    Jeder Zielhost bekommt einen eigenen RateLimiter - Anfragen an
    verschiedene Archive duerfen parallel laufen, Anfragen an denselben
    Host werden serialisiert. Das ermoeglicht parallele Katalog-Abfragen
    pro Kachel, ohne die Archive zu fluten.
    """

    def __init__(self, intervall_sekunden: float):
        self.intervall = max(0.0, intervall_sekunden)
        self._limiters: dict[str, RateLimiter] = {}
        self._lock = threading.Lock()

    def warte_fuer(self, host: str):
        """Blockiert, bis der naechste Slot fuer `host` frei ist."""
        with self._lock:
            limiter = self._limiters.get(host)
            if limiter is None:
                limiter = self._limiters[host] = RateLimiter(self.intervall)
        limiter.warte()

    def warte(self):
        """Fallback ohne Host-Angabe: globaler Slot ueber alle Hosts."""
        with self._lock:
            limiter = self._limiters.get("*")
            if limiter is None:
                limiter = self._limiters["*"] = RateLimiter(self.intervall)
        limiter.warte()
