# Ampsteuerung - control program for CVR DSP-3004 and IPD 2400
# Copyright (C) 2026 Tobias McFadden
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""netz.py - ein gemeinsamer Zugang fuer alle Programmteile, damit Ueberwachung und Setup gleichzeitig laufen.

CvrNetz:  Die CVR sprechen nur mit EINEM Port am PC. Ein Faden empfaengt, alle Anfragenden sehen alle Antworten.
Lauscher: Die IPD melden sich per Rundruf. Ein Faden hoert dauernd zu, statt dass jede Verbindung den Port kurz belegt."""

import collections
import socket
import sys
import threading
import time

import cvr_lesen as C
import ipd_lesen as I


class CvrNetz:
    def __init__(self, port, amp_port):
        self.v = C.Verbindung(port, amp_port=amp_port)
        if sys.platform == "win32":  # sonst bricht "Port zu" eines fremden Geraets das Empfangen ab
            try:
                import ctypes

                aus, n = ctypes.c_ulong(0), ctypes.c_ulong(0)
                s = next(x for x in vars(self.v).values() if isinstance(x, socket.socket))
                ctypes.windll.ws2_32.WSAIoctl(
                    ctypes.c_size_t(s.fileno()),
                    ctypes.c_ulong(0x9800000C),
                    ctypes.byref(aus),
                    4,
                    None,
                    0,
                    ctypes.byref(n),
                    None,
                    None,
                )
            except Exception:  # noqa: BLE001  nur eine Verbesserung
                pass
        self.neu, self.post, self.nr = threading.Condition(), collections.deque(maxlen=600), 0
        self.lokal, self.ende = threading.local(), False
        threading.Thread(target=self._lauf, daemon=True).start()

    def _lauf(self):
        while not self.ende:
            try:
                for ip, m in self.v.empfangen(time.time() + 0.5):
                    with self.neu:
                        self.nr += 1
                        self.post.append((self.nr, ip, m))
                        self.neu.notify_all()
            except (
                OSError,
                ValueError,
                IndexError,
                KeyError,
            ):  # Windows meldet hier auch "Gegenstelle nicht erreichbar"
                if not self.ende:
                    time.sleep(0.02)

    def senden(self, ip, paket):
        self.lokal.ab = self.nr  # ab hier kann die Antwort kommen
        self.v.senden(ip, paket)

    def empfangen(self, bis):
        n = getattr(self.lokal, "ab", self.nr)
        while True:
            with self.neu:
                da = [x for x in self.post if x[0] > n]
                if not da:
                    rest = bis - time.time()
                    if rest <= 0:
                        return
                    self.neu.wait(rest)
                    continue
            for x in da:
                n = self.lokal.ab = x[0]
                yield x[1], x[2]
            if time.time() >= bis:
                return

    def frage(self, ip, fc, kanal=0, aus=0, warten=2.0, versuche=3):
        return C.Verbindung.frage(self, ip, fc, kanal, aus, warten, versuche)

    def zu(self):
        """Fuer das Setup: die Verbindung gehoert allen und bleibt offen."""

    def schluss(self):
        self.ende = True
        self.v.s.close()


class Zugang:
    """Haelt genau ein CvrNetz und oeffnet es bei Bedarf neu."""

    def __init__(self, port, amp_port):
        self.port, self.amp_port, self.netz, self.lock = port, amp_port, None, threading.Lock()

    def __call__(self):
        with self.lock:
            if self.netz is None or self.netz.ende:
                try:
                    self.netz = CvrNetz(self.port, self.amp_port)
                except SystemExit:
                    raise SystemExit(
                        "Die CVR-Software läuft noch. Bitte schließen, sonst sehe ich die CVR nicht."
                    )
            return self.netz

    def schluss(self):
        with self.lock:
            if self.netz:
                self.netz.schluss()


class Lauscher:
    def __init__(self, port=None):
        self.port, self.da, self.neu, self.fehler, self.ende = (
            port or I.UDP_PORT,
            {},
            threading.Condition(),
            "",
            False,
        )
        threading.Thread(target=self._lauf, daemon=True).start()

    def _lauf(self):
        while not self.ende:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                else:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("", self.port))
                s.settimeout(1)
                self.fehler = ""
                while not self.ende:
                    try:
                        d, (ip, _) = s.recvfrom(2048)
                    except socket.timeout:
                        continue
                    a = I.ansage_lesen(d)
                    if a:
                        with self.neu:
                            self.da[ip] = (time.monotonic(), a)
                            self.neu.notify_all()
            except OSError:
                self.fehler = (
                    "IntelliDrive läuft noch. Bitte schließen, sonst sehe ich die IPD nicht."
                )
                time.sleep(3)
            finally:
                s.close()

    def suchen(self, dauer, nur_ip=None, port=None):
        """Ersetzt ipd_lesen.suchen: wartet auf frische Ansagen."""
        t = time.monotonic()
        if self.fehler:
            sys.exit(self.fehler)
        with self.neu:
            while time.monotonic() < t + dauer:
                if nur_ip and self.da.get(nur_ip, (0,))[0] > t:
                    break
                self.neu.wait(max(0.01, t + dauer - time.monotonic()))
            return {ip: a for ip, (z, a) in self.da.items() if z > t}

    def alle(self, alter=15):
        with self.neu:
            return {ip: a for ip, (z, a) in self.da.items() if time.monotonic() - z < alter}
