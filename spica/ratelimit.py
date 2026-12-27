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
