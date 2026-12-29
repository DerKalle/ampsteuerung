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
"""ipd_link.py 0.2 - verlaessliche Verbindung zu einem IPD (Grundlage fuer die spaetere Oberflaeche).

Am echten Amp gelernt (22.12., Serientest durch REVIEW): Der Amp beantwortet jedes Paket. "DDA" = angenommen,
"DDN" = abgelehnt (kam fast nur, wenn das naechste Paket zu schnell folgte). Werte kommen oft erst mit einem
spaeteren Rahmen als die Anfrage. Deshalb hier: nur DDA zaehlt, nach DDN kurz warten und neu senden,
Werte aus jedem Rahmen sammeln, nach dem Schreiben immer zuruecklesen.
"""
import socket
import time

import ipd_lesen as L

VERSION = "0.2"
uhr = time.perf_counter            # monotonic() springt unter Windows in 15-ms-Schritten


class Link:
    def __init__(self, ip, port=L.TCP_PORT, ansage=True, pause=0.06):
        self.ip, self.port, self.ansage, self.pause = ip, port, ansage, pause
        self.s, self.hw_id, self.pc_id = None, 0, 1
        self.zahl = {"A": 0, "N": 0, "stumm": 0, "neu": 0}
        self.frei = 0.0            # frueheste Zeit fuer das naechste Paket

    def zu(self):
        if self.s:
            self.s.close()
        self.s = None

    def _verbinden(self):
        fehler = None
        for v in range(4):
            if self.ansage:
                self.hw_id = L.suchen(4, self.ip).get(self.ip, {}).get("hw_id", self.hw_id)
            try:
                self.s = socket.create_connection((self.ip, self.port), timeout=3)
                self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.puffer, self.pc_id = b"", 1 + 60 * v
                self.zahl["neu"] += 1
                return
            except OSError as f:
                fehler = f
                self.zu()
                time.sleep(1.5)
        raise ConnectionError("keine Verbindung: %s" % fehler)

    def _rahmen(self):
        """Schneidet einen Rahmen aus dem Strom: (typ, pc_echo, hw_id, werte) oder None."""
        while True:
            i = self.puffer.find(b"DD")
            if i < 0:
                self.puffer = self.puffer[-1:]
                return None
            self.puffer = self.puffer[i:]
            if len(self.puffer) < 42:
                return None
            if self.puffer[2:3] == b"N" and self.puffer[41:42] == b"Q":
                r, self.puffer = self.puffer[:42], self.puffer[42:]
                return "N", r[39], r[40], {}
            if self.puffer[2:3] == b"A":
                for n in range(42, len(self.puffer) + 1):
                    if self.puffer[n - 1:n] == b"Q":
                        try:
                            hw, w = L.rahmen_lesen(self.puffer[:n])
                        except L.Rahmenfehler:
                            continue
                        echo = self.puffer[n - 3]
                        self.puffer = self.puffer[n:]
                        return "A", echo, hw, w
                if len(self.puffer) < 1500 and self.puffer.find(b"DD", 42) < 0:
                    return None
            self.puffer = self.puffer[2:]

    def einmal(self, bauen):
        """Sendet ein Paket genau einmal: ("A"/"N"/"stumm", Werte). bauen(hw_id, pc_id) -> Paket."""
        if self.s is None:
            self._verbinden()
        rest = self.frei - uhr()
        if rest > 0:
            time.sleep(rest)
        self.s.sendall(bauen(self.hw_id, self.pc_id))
        bis, typ, werte = uhr() + 0.4, None, {}
        while typ is None and uhr() < bis:
            self.s.settimeout(max(0.001, bis - uhr()))
            try:
                d = self.s.recv(4096)
            except socket.timeout:
                break
            if not d:
                raise ConnectionError("Amp hat die Verbindung geschlossen")
            self.puffer += d
            while (r := self._rahmen()) is not None:
                self.hw_id = r[2]
                werte.update(r[3])
                if r[1] == self.pc_id:
                    typ = r[0]
        typ = typ or "stumm"
        self.zahl[typ] += 1
        self.pc_id = self.pc_id % 254 + 1
        self.frei = uhr() + self.pause
        return typ, werte

    def sicher(self, bauen, versuche=20):
        """Wiederholt bis zur Annahme. Liefert die mitgelieferten Werte."""
        werte = {}
        for i in range(versuche):
            typ, w = self.einmal(bauen)
            werte.update(w)
            if typ == "A":
                return werte
            self.frei = uhr() + self.pause * (1 + min(i, 4))
        raise ConnectionError("Amp nimmt das Paket nicht an")

    def lesen(self, adressen, runden=12):
        """Liest Adressen. Die Antwort kann auch in einem spaeteren Rahmen stecken."""
        werte, offen = {}, list(dict.fromkeys(adressen))
        for _ in range(runden):
            for a in offen:
                werte.update(self.sicher(lambda hw, pc: L.leseanfrage(a, hw, pc)))
            offen = [a for a in offen if a not in werte]
            if not offen:
                return {a: werte[a] for a in adressen}
        raise ConnectionError("%d Werte ohne Antwort" % len(offen))

    def schreiben(self, bauen, adresse, soll, versuche=5, frist=1.2):
        """Schreibt, bis der Amp annimmt UND der Wert zurueckgelesen ist. (Versuche oder None, ms, letzter Wert)"""
        t, ist = uhr(), None
        for i in range(1, versuche + 1):
            self.sicher(bauen)
            ende = uhr() + frist
            while uhr() < ende:
                ist = self.sicher(lambda hw, pc: L.leseanfrage(adresse, hw, pc)).get(adresse, ist)
                if ist == soll:
                    return i, round((uhr() - t) * 1000), ist
        return None, None, ist
