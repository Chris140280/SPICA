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

    def verlange(self, faktor: float, maximum: float):
        """Vergroessert das Intervall (bei Serverfehlern des Hosts)."""
        with self._lock:
            self.intervall = min(self.intervall * faktor, maximum)

    def erhole(self, basis: float, faktor: float):
        """Naehert das Intervall bei Erfolg wieder der Basis an."""
        with self._lock:
            if self.intervall > basis:
                self.intervall = max(basis, basis + (self.intervall - basis) * faktor)


class RateLimiterPool:
    """Pro-Host-Ratenbegrenzer (thread-sicher), optional adaptiv.

    Jeder Zielhost bekommt einen eigenen RateLimiter - Anfragen an
    verschiedene Archive duerfen parallel laufen, Anfragen an denselben
    Host werden serialisiert. Das ermoeglicht parallele Katalog-Abfragen
    pro Kachel, ohne die Archive zu fluten.

    Bei `adaptiv=True` meldet der Crawler Serverfehler (5xx, Timeout,
    Verbindungsabbruch) und Erfolge zurueck: Nach Fehlern verdoppelt sich
    das Intervall des Hosts (bis `max_intervall`), nach Erfolgen naehert
    es sich wieder der Basis an. So drosselt SPICA Archive in
    Stoerungsphasen automatisch, statt mit voller Rate weiterzufragen.
    """

    FEHLER_FAKTOR = 2.0    # Intervall-Verdopplung pro gemeldetem Fehler
    ERHOLUNG_FAKTOR = 0.8  # Restabstand zur Basis nach einem Erfolg

    def __init__(self, intervall_sekunden: float, adaptiv: bool = True,
                 max_intervall: float = 60.0):
        self.basis = max(0.0, intervall_sekunden)
        self.adaptiv = adaptiv
        self.max_intervall = max(self.basis, max_intervall)
        self._limiters: dict[str, RateLimiter] = {}
        self._lock = threading.Lock()

    def _limiter_fuer(self, host: str) -> RateLimiter:
        with self._lock:
            limiter = self._limiters.get(host)
            if limiter is None:
                limiter = self._limiters[host] = RateLimiter(self.basis)
            return limiter

    def warte_fuer(self, host: str):
        """Blockiert, bis der naechste Slot fuer `host` frei ist."""
        self._limiter_fuer(host).warte()

    def warte(self):
        """Fallback ohne Host-Angabe: globaler Slot ueber alle Hosts."""
        self._limiter_fuer("*").warte()

    def melde_fehler(self, host: str, exception: Exception | None = None):
        """Verlangsamt den Host nach einem Serverfehler."""
        if not self.adaptiv:
            return
        self._limiter_fuer(host).verlange(self.FEHLER_FAKTOR, self.max_intervall)

    def melde_erfolg(self, host: str):
        """Naehert das Intervall des Hosts bei Erfolg wieder der Basis an."""
        if not self.adaptiv:
            return
        self._limiter_fuer(host).erhole(self.basis, self.ERHOLUNG_FAKTOR)
