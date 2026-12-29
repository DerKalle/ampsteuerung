#!/usr/bin/env python3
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
"""live.py - Dauerverbindung zu allen Amps: Messwerte lesen, einzelne Werte setzen und nachpruefen, aufzeichnen.

Grundsatz: Jeder Amp hat Soll- und Ist-Werte. Gesendet wird, bis der zurueckgelesene Ist-Wert dem Soll entspricht.
Schreiben kann dieser Teil nur, was in Ipd.PARAM und Cvr.PARAM steht, innerhalb der dortigen Grenzen, dazu
Einschalten/Standby am IPD. Keine Presets, Limiter, Passwoerter, Netzwerk- oder Firmwarebefehle.
"""

import collections
import contextlib
import math
import os
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cvr_lesen as C  # noqa: E402
import ipd_lesen as I  # noqa: E402
from ipd_link import Link  # noqa: E402
from regie import BAENDER  # noqa: E402

uhr = time.perf_counter
HIER = os.path.dirname(os.path.abspath(__file__))
RUHE_S = 12  # so lange vor dem Standby keine Verbindung: erst dann merkt sich der IPD "stumm" (Messung 23.12.: ab 9 s immer)
HOCH_S = 10  # so lange nach dem Einschalten nimmt der IPD Mute nicht sicher an (gemessen: etwa 7 s)
DAUER_S = 30  # Zeitkonstante der angezeigten Dauerleistung
OFFEN_S = (
    30  # so lange nach dem Einschalten kann ein IPD-Ausgang trotz Mute offen sein (Messung 22.12.)
)


def i8(b):
    return [x - 256 if x > 127 else x for x in b]


class Amp:
    """Gemeinsames Soll/Ist-Verhalten."""

    typ, kanaele, PARAM = "?", 0, {}
    gelesen, setup_live = 0, False

    def __init__(self, ip):
        self.ip, self.name, self.preset = ip, "?", "?"
        self.ist, self.soll, self.start = {}, {}, {}
        self.fehlt, self.versuche, self.dauer = {}, {}, []
        self.bestaetigt, self.eq_aus, self.war_stumm = {}, "", set()
        self.mess = {"ein": [], "aus": [], "red": [], "temp": []}
        self.letzte, self.rate, self.fehler, self.standby = 0.0, 0.0, "verbinde ...", None
        self.quadrat = [0.0] * 4
        self.sammel, self.sammel_schloss = {}, threading.Lock()
        self.befehl, self.schloss, self.ende = None, threading.RLock(), False
        self.baender, self.hinweis, self.eq_neu, self.regie, self.ein_seit = (
            {},
            [],
            False,
            None,
            None,
        )
        self.sub = [False] * self.kanaele
        self.fremd, self.eq_fremd = None, False  # letzte Aenderung am Geraet
        self.leih, self.frei, self.verlauf, self.eimer = (
            False,
            threading.Event(),
            collections.deque(maxlen=4320),
            None,
        )
        self.vor_mute = None  # Mute vor dem Standby (Weg ueber Auftrag: CVR und Setup)
        self.vorb, self.vor_standby, self.dicht = (
            None,
            {},
            False,
        )  # Standby-Vorbereitung bis, Mute davor, IPD hat sich stumm gemerkt

    def anzeige(self):
        return (
            self.name
            if self.name.startswith(self.typ)
            else "%s %s" % (self.typ, self.ip if self.name == "?" else self.name)
        )

    def band_karte(self):
        return {str(k): list(b) for k, b in self.baender.items()}

    def karte_setzen(self, frei):
        """frei: {kanal: [physische Baender]}. Nimmt je Kanal die ersten vier."""
        with self.schloss:
            self.baender = {k: b[:BAENDER] for k, b in frei.items()}
            self.hinweis = [
                "Eingang %d: nur %d freie EQ-Bänder, Gruppen-EQ unvollständig" % (k + 1, len(b))
                for k, b in frei.items()
                if len(b) < BAENDER
            ]

    def nur_umbenannt(self, ist):
        """Stehen unsere EQ-Werte noch genau in ihren Baendern, wurde nur gespeichert/umbenannt, nicht neu geladen."""
        mit = {p.split("/", 1)[1] for p, w in self.soll.items() if p.startswith("eqdb") and w}
        return bool(mit) and all(
            self.gleich(p, ist.get(p), w)
            for p, w in self.soll.items()
            if p.startswith("eq") and p.split("/", 1)[1] in mit
        )

    def preset_neu(self):
        """Anderes Preset geladen: alles Gemerkte verwerfen."""
        with self.schloss:
            eq = any(p.startswith("eq") for p in self.soll)
            self.war_stumm = {
                p
                for p in set(self.soll) | set(self.ist)
                if p.startswith("mute") and self.soll.get(p, self.ist.get(p)) == 1
            }
            self.soll, self.start, self.fehlt, self.versuche, self.ist, self.bestaetigt = (
                {},
                {},
                {},
                {},
                {},
                {},
            )
            self.eq_neu, self.vor_standby, self.eq_fremd = self.eq_neu or eq, {}, False
        if self.regie:
            self.regie.preset_gewechselt(self)

    def setzen(self, p, wert):
        """Soll-Wert von der Oberflaeche. Liefert Fehlertext oder None."""
        d = self.PARAM.get(p.split("/")[0])
        if d is None or p not in self.ist:
            return "unbekannter Wert " + p
        lo, hi, stellen = d
        wert = float(wert)
        if wert != wert:
            return "keine Zahl"
        if wert != self.start.get(p):  # Ausgangswerte unveraendert (ungerundet) zurueckgeben
            wert = round(min(hi, max(lo, wert)), stellen)
        with self.schloss:
            self.start.setdefault(p, self.ist[p])
            self.soll[p] = wert
            self.vor_standby.pop(p, None)
            (self.vor_mute or {}).pop(p, None)
            self.bestaetigt.pop(p, None)
            self.versuche[p], self.fehlt[p] = 0, ""

    def offen(self):
        with self.schloss:
            for p, w in self.soll.items():
                if self.gleich(p, self.ist.get(p), w):
                    self.bestaetigt[p] = (
                        w  # stand schon so im Amp: weicht es spaeter ab, war es jemand am Geraet
                    )
            return [
                p
                for p, w in self.soll.items()
                if not self.gleich(p, self.ist.get(p), w)
                and self.versuche.get(p, 0) < 8
                and not (self.standby and (self.typ == "IPD" or p.startswith("mute")))
            ]  # im Standby zeigt der IPD einen aelteren Stand

    def von_aussen(self, p):
        """Unser Wert war angekommen und ist jetzt anders: Aenderung am Geraet oder mit anderer Software."""
        return (
            not (self.regie and self.regie.sperre)
            and self.ist.get(p) is not None
            and self.bestaetigt.get(p) == self.soll.get(p)
        )

    def uebernehmen(self, p):
        """Aenderung am Geraet gilt: Soll nachfuehren statt zurueckschreiben."""
        if self.regie:
            self.regie.von_aussen(self, p, self.soll.get(p), self.ist.get(p))

    @contextlib.contextmanager
    def leihen(self, art):
        """Der Amp gehoert so lange dem Setup. art: lesen | mute (Ausgaenge danach anders, Preset gleich) | preset (alles neu)."""
        if self.leih:
            raise RuntimeError("Mit diesem Amp läuft schon ein Auftrag")
        if self.vorb:
            raise RuntimeError("Der Amp geht gerade in den Standby, bitte kurz warten")
        self.frei.clear()
        self.leih = True
        try:
            if self.letzte and not self.frei.wait(20):
                raise RuntimeError("Der Amp ist noch beschäftigt, bitte noch einmal versuchen")
            yield
        finally:
            with self.schloss:
                if art != "lesen":  # alte Mute-Wuensche nie von selbst wiederherstellen
                    for d in (self.soll, self.start, self.bestaetigt, self.versuche, self.fehlt):
                        for p in [p for p in d if p.startswith("mute")]:
                            del d[p]
                    self.standby, self.ein_seit, self.vor_standby, self.fehlschlag = (
                        None,
                        None,
                        {},
                        "",
                    )
            if art == "preset":
                self.vor_mute = None
                self.preset_neu()
                self.war_stumm, self.baender, self.preset_da = set(), {}, None
            self.bereit, self.gelesen, self.leih = False, 0, False

    def ergebnis(self, p, ok, ms):
        with self.schloss:
            if ok:
                self.fehlt[p], self.versuche[p] = "", 0
                self.bestaetigt[p] = self.soll.get(p)
                self.dauer = (self.dauer + [ms])[-50:]
            else:
                self.versuche[p] = self.versuche.get(p, 0) + 1
                self.fehlt[p] = "nicht bestaetigt (%d. Versuch)" % self.versuche[p]

    @staticmethod
    def gleich(p, a, b):
        return a is not None and abs(a - b) < (
            0.6 if p.startswith("eqhz") else 0.051 if p.startswith("eqq") else 0.006
        )  # Pegel: IPD zaehlt in 0,01 dB

    def zurueck(self):
        with self.schloss:
            self.vor_standby = {}
            for p, w in self.start.items():
                self.soll[p], self.versuche[p] = w, 0
                self.bestaetigt.pop(p, None)

    def stand(self):
        with self.schloss:
            warten = {
                p: (
                    "Standby: wird nach dem Einschalten gesetzt"
                    if self.standby and (self.typ == "IPD" or p.startswith("mute"))
                    else self.fehlt.get(p) or "wird gesendet"
                )
                for p, w in self.soll.items()
                if not self.gleich(p, self.ist.get(p), w)
            }
            d = sorted(self.dauer)
            return {
                "ip": self.ip,
                "typ": self.typ,
                "name": self.name,
                "preset": self.preset,
                "kanaele": self.kanaele,
                "id": "%s %s" % (self.typ, self.ip),
                "sub": self.sub,
                "leih": self.leih,
                "ist": dict(self.ist),
                "soll": dict(self.soll),
                "warten": warten,
                "mess": self.mess,
                "standby": self.standby,
                "dicht": self.dicht,
                "eq_fremd": self.eq_fremd,
                "fremd": self.fremd[0] if self.fremd and uhr() - self.fremd[1] < 20 else "",
                "vorb": max(0, round(self.vorb - uhr())) if self.vorb else None,
                "oeffnet": sorted(
                    int(p[5:]) + 1
                    for p, w in (self.vor_standby or self.mute_danach()).items()
                    if not w
                )
                if self.standby
                else [],
                "fehler": (
                    "IPD startet noch"
                    if self.fehler and self.ein_seit and uhr() - self.ein_seit < HOCH_S
                    else self.fehler
                )
                or getattr(self, "fehlschlag", ""),
                "hinweis": list(self.hinweis),
                "eq_aus": self.eq_aus,
                "wieder_offen": sorted(
                    int(p[5:]) + 1
                    for p in self.war_stumm
                    if self.ist.get(p) == 0 and p not in self.soll
                ),
                "eq_neu": self.eq_neu,
                "offen_s": max(0, round(OFFEN_S - (uhr() - self.ein_seit))) if self.ein_seit else 0,
                "alter_ms": round((uhr() - self.letzte) * 1000) if self.letzte else None,
                "rate": round(self.rate, 1),
                "ms": d[len(d) // 2] if d else None,
                "ms_max": d[-1] if d else None,
            }

    def mute_danach(self):
        """Welches Mute nach dem Einschalten gelten soll: Stand von vor dem Standby, sonst der, den der Amp jetzt meldet."""
        jetzt = {
            p: self.soll.get(p, w)
            for p, w in self.ist.items()
            if p.startswith("mute") and w is not None
        }
        return (
            {**jetzt, **self.vor_mute} if self.vor_mute and jetzt and all(jetzt.values()) else jetzt
        )

    def gemessen(self):
        t = uhr()
        if self.letzte:
            self.rate = 0.9 * self.rate + 0.1 / max(t - self.letzte, 1e-4)
        dt, self.letzte, self.fehler = min(1.0, t - self.letzte) if self.letzte else 0.0, t, ""
        if self.typ == "CVR":  # Dauerleistung: quadratisches Mittel, Zeitkonstante 30 s
            q = self.quadrat
            for k, v in enumerate(self.mess.get("aus") or []):
                q[k] += (v * v - q[k]) * (1 - math.exp(-dt / DAUER_S))
            self.mess["dauer"] = [round(math.sqrt(x), 3) for x in q]
        with self.sammel_schloss:  # fuer die Datei: Hoechstwert und Mittel je Sekunde
            v, i = self.mess.get("aus") or [], self.mess.get("strom") or []
            self.mess["va"] = (
                [round(a * b, 2) for a, b in zip(v, i)] if self.typ == "CVR" else []
            )  # Volt x Ampere aus derselben Meldung
            for n in ("ein", "aus", "red", "strom", "va", "dauer"):
                for k, x in enumerate(self.mess.get(n) or []):
                    if n == "ein" and self.typ == "CVR":
                        x *= 10 ** (
                            (43 - (self.mess.get("amp_gain") or [37] * 4)[k]) / 20
                        )  # Rohwert -> Volt an der Buchse
                    s = self.sammel.setdefault((n, k), [abs(x) if n == "red" else x, 0.0, 0, 0.0])
                    s[0], s[1], s[2], s[3] = (
                        max(s[0], abs(x) if n == "red" else x),
                        s[1] + abs(x),
                        s[2] + 1,
                        s[3] + x * x,
                    )

    def sekunde(self):
        with self.sammel_schloss:
            s, self.sammel = self.sammel, {}
        li = lambda n, f: " ".join(
            ("%.3f" % f(s[(n, k)])).rstrip("0").rstrip(".").replace(".", ",")
            for k in range(self.kanaele)
            if (n, k) in s
        )
        mittel = lambda x: x[1] / x[2]
        return [
            li("ein", lambda x: x[0]),
            li("ein", mittel) if self.typ == "CVR" else "",
            li("aus", lambda x: x[0]),
            li("aus", lambda x: math.sqrt(x[3] / x[2])) if self.typ == "CVR" else "",
            li("red", lambda x: x[0]),
            li("strom", lambda x: x[0]),
            li("va", lambda x: x[0]),
            li("va", mittel),
            li("dauer", lambda x: x[0]),
        ]

    def merken(self, sek, m, weg):
        """Verlauf fuer die Anzeige: ein Punkt je 5 s, 6 Stunden lang."""
        z = lambda i: [float(x.replace(",", ".")) for x in sek[i].split()]  # noqa: E731
        t = int(time.time()) // 5
        if self.eimer is None or self.eimer["t"] != t:
            if self.eimer:
                self.verlauf.append(self.eimer)
            self.eimer = {"t": t, "aus": [], "dauer": [], "red": [], "temp": None}
        if weg:
            return
        e = self.eimer
        for n, i in (("aus", 2), ("dauer", 8), ("red", 4)):
            neu = z(i)
            e[n] = [max(a, b) for a, b in zip(e[n], neu)] if e[n] and neu else e[n] or neu
        temp = [x for x in m.get("temp") or [] if x < 200]
        e["temp"] = max(temp) if temp else None


class Ipd(Amp):
    typ, kanaele = "IPD", 2
    PARAM = {
        "gain": (-48, 0, 1),
        "mute": (0, 1, 0),
        "eqdb": (-12, 12, 1),
        "eqhz": (20, 20000, 0),
        "eqq": (0.2, 25, 1),
        "eqtyp": (128, 136, 0),
        "eqein": (0, 1, 0),
    }

    def __init__(self, ip, port=I.TCP_PORT, ansage=True):
        super().__init__(ip)
        self.link = Link(ip, port, ansage, pause=0.0)
        self.adr, self.tief = {}, {}
        for k in (0, 1):
            self.adr["gain/%d" % k], self.adr["mute/%d" % k] = (
                (0, 0, 128 + k, 0),
                (7, 14, 128 + k, 0),
            )
        self.reihe = list(self.adr.items())
        self.bereit, self.preset_da, self.hoch, self.fehlschlag = False, None, False, ""
        self.info = (
            [(13, 35, 0, 0), (9, 16, 0, 0), (13, 16, 0, 0)]
            + [(6, 4, 128 + k, 0) for k in (0, 1)]
            + [(3, f, 128 + k, 0) for k in (0, 1) for f in (1, 24)]
        )

    def alle_lesen(self, adressen):
        """Liest, bis jede Adresse beantwortet ist (Werte kommen teils erst mit einem spaeteren Rahmen)."""
        werte, offen = {}, list(adressen)
        for _ in range(12):
            for a in offen:
                werte.update(self.lesen(a))
                time.sleep(0.005)
            offen = [a for a in offen if a not in werte]
            if not offen:
                return werte
        raise ConnectionError("%d Werte ohne Antwort" % len(offen))

    def einrichten(self):
        """Nach Verbindung oder Presetwechsel: freie Eingangsbaender suchen und Anfangswerte lesen."""
        self.alle_lesen([(9, 16, 0, 0)])
        if self.baender and self.preset_da is not None:
            w = self.alle_lesen(self.adr.values())
            ist = {p: self.zahl(a, w[a]) for p, a in self.adr.items()}
            if self.preset == self.preset_da or self.nur_umbenannt(
                ist
            ):  # Baender behalten, sonst laege der EQ doppelt an
                with self.schloss:
                    self.ist, self.preset_da, self.bereit = ist, self.preset, True
                return
            self.preset_neu()
        w = self.alle_lesen(
            [(5, f, k, b) for k in (0, 1) for b in range(10) for f in (0, 3, 24)] + [(9, 16, 0, 0)]
        )
        frei = {
            k: [
                b
                for b in range(9, -1, -1)
                if not w[(5, 24, k, b)][0]
                or (w[(5, 3, k, b)][0] == 128 and w[(5, 0, k, b)] == b"\0\0")
            ]
            for k in (0, 1)
        }
        self.karte_setzen(frei)
        adr = {p: a for p, a in self.adr.items() if not p.startswith("eq")}
        for k, bs in self.baender.items():
            for i, b in enumerate(bs):
                for n, f in (("eqdb", 0), ("eqhz", 1), ("eqq", 2), ("eqtyp", 3), ("eqein", 24)):
                    adr["%s/%d/%d" % (n, k, i)] = (5, f, k, b)
        w = self.alle_lesen(adr.values())
        with self.schloss:
            self.adr, self.reihe = adr, list(adr.items())
            self.ist = {p: self.zahl(a, w[a]) for p, a in adr.items()}
        self.preset_da, self.bereit = self.preset, True

    def austausch(self, bauen):
        """Ein Paket bis zur Annahme; Pegel aus jedem Rahmen mitnehmen."""
        werte = {}
        for i in range(30):
            typ, w = self.link.einmal(bauen)
            werte.update(w)
            self._auswerten(w)
            if typ == "A":
                return werte
            time.sleep(0.002)
        raise ConnectionError("Amp nimmt nichts an")

    def _auswerten(self, w):
        for op, z in ((11, "roh"), (1, "ein"), (2, "aus"), (7, "red_ein"), (8, "red")):
            if (op,) in w:
                self.mess[z] = i8(w[(op,)])
                if op == 2:
                    self.gemessen()
        for a, b in w.items():
            if a == (13, 35, 0, 0):
                sb = bool(b[3] & 4)
                if self.standby is not None and sb != self.standby:
                    self.standby_wechsel(sb)
                self.standby = sb
                self.mess["schutz"] = bool(b[3] & 0x20)
            elif a in ((9, 16, 0, 0), (13, 16, 0, 0)):
                setattr(self, "preset" if a[0] == 9 else "name", I.wert(a, b))
            elif a[:2] == (6, 4) and a[2] in (
                128,
                129,
            ):  # der Amp schickt auch Werte, die niemand angefragt hat
                self.mess.setdefault("limit", [None, None])[a[2] - 128] = I.wert(a, b)
            elif a[0] == 3 and a[1] in (1, 24) and a[2] in (128, 129):
                self.tief[a[1:3]] = self.zahl(a, b)
                self.sub = [
                    bool(self.tief.get((24, 128 + k))) and self.tief.get((1, 128 + k), 2e4) < 400
                    for k in (0, 1)
                ]
            elif self.bereit:  # Werte kommen oft erst mit einem spaeteren Rahmen: nicht verwerfen
                p = next((q for q, x in self.reihe if x == a), None)
                if p:
                    self.ist[p] = self.zahl(a, b)

    def standby_wechsel(self, sb):
        """Mute haelt im IPD nicht verlaesslich ueber Standby: Stand davor merken und nach dem Einschalten neu setzen."""
        with self.schloss:
            if sb:
                self.ein_seit = None
                self.dicht = (
                    self.vorb is not None
                )  # am Geraet ausgeschaltet: keine Ruhepause, also nicht dicht
                if not self.dicht:
                    self.vor_standby = {}
            else:
                self.ein_seit, self.hoch = uhr(), False
                self.bestaetigt = {}  # der IPD kommt evtl. mit einem aelteren Stand hoch: das ist keine Aenderung von Hand
                self.versuche = {}  # was im Standby scheiterte, jetzt noch einmal versuchen
            for k in (0, 1):
                p = "mute/%d" % k
                w = self.soll.get(p, self.ist.get(p))
                if w is not None:
                    self.start.setdefault(p, w)
                    self.soll[p], self.versuche[p] = w, 0
                    self.bestaetigt.pop(p, None)
                    if not sb:
                        self.ist[p] = None if w else self.ist[p]  # erzwingt neues Setzen von Mute
        if self.regie:
            self.regie.notiz("%s: %s" % (self.anzeige(), "Standby" if sb else "eingeschaltet"))

    def standby_vorbereiten(self):
        """Stumm, Verbindung ruhen lassen, dann Standby. Sonst startet der IPD mit einem aelteren Stand (etwa 2 s offen)."""
        if self.standby:
            return
        muten = ("mute/0", "mute/1")
        with self.schloss:
            vor = {p: self.soll.get(p, self.ist[p]) for p in muten}
            for p in muten:
                self.start.setdefault(p, self.ist[p])
                self.soll[p], self.versuche[p] = 1, 0
                self.bestaetigt.pop(p, None)
            self.vorb, grund = uhr() + RUHE_S + 2, "abgebrochen"
        try:
            for p in muten:
                for _ in range(5):
                    self.ist[p] = self.zahl(
                        self.adr[p], self.alle_lesen([self.adr[p]])[self.adr[p]]
                    )
                    if self.ist[p] == 1:
                        break
                    self.schreiben(p)
            if any(self.ist[p] != 1 for p in muten):
                grund = "Mute wurde nicht angenommen"
                return
            self.link.zu()
            bis = self.vorb = uhr() + RUHE_S
            while uhr() < bis:
                if self.befehl or self.ende or any(self.soll.get(p) != 1 for p in muten):
                    return
                time.sleep(0.1)
            w = self.alle_lesen([self.adr[p] for p in muten] + [(9, 16, 0, 0)])
            if self.preset != self.preset_da:
                grund = "inzwischen wurde ein anderes Preset geladen"
                return
            if any(self.zahl(self.adr[p], w[self.adr[p]]) != 1 for p in muten):
                grund = "Ausgang ist nicht mehr stumm"
                return
            if self.befehl or any(self.soll.get(p) != 1 for p in muten):
                return
            self.vor_standby = dict(vor)
            for versuch in range(
                4
            ):  # der IPD geht manchmal in Standby, ohne den Befehl zu bestaetigen: neu verbinden, nachsehen
                try:
                    if versuch == 0:
                        self.power(4)
                    bis = uhr() + (5 if versuch == 0 else 1)
                    while not self.standby and uhr() < bis:
                        self.lesen((13, 35, 0, 0))
                    break
                except (OSError, ConnectionError):
                    if versuch == 3:
                        raise
                    self.link.zu()
                    time.sleep(1)
            grund = "" if self.standby else "der IPD ist nicht in Standby gegangen"
        except Exception:
            grund = "Verbindung verloren"
            raise
        finally:
            if self.befehl == 5:  # "Abbrechen" ist kein Einschalten
                self.befehl = None
            with self.schloss:
                if grund:
                    self.vor_standby = {}
                    for (
                        p
                    ) in muten:  # nur zuruecknehmen, was nicht inzwischen von Hand geaendert wurde
                        if self.soll.get(p) == 1:
                            self.soll[p], self.versuche[p] = vor[p], 0
                            self.bestaetigt.pop(p, None)
                self.vorb = None
            if grund and self.regie:
                self.regie.notiz("%s: Standby nicht ausgeführt, %s" % (self.anzeige(), grund))
            self.fehlschlag = (
                "Standby nicht ausgeführt: " + grund if grund and grund != "abgebrochen" else ""
            )

    def power(self, n):
        self.austausch(self.schreibpaket((11, 26, 0, n), b"\1"))
        time.sleep(1)
        self.austausch(self.schreibpaket((11, 26, 0, n), b"\0"))

    def hochgefahren(self):
        """Der IPD nimmt Mute jetzt an: alte Fehlversuche vergessen und den Zustand von vor dem Standby herstellen."""
        with self.schloss:
            self.versuche, self.bestaetigt = {}, {}
            for p, w in (self.vor_standby or self.vor_mute or {}).items():
                self.soll[p] = w
                self.bestaetigt.pop(p, None)
            self.vor_standby, self.vor_mute, self.hoch = {}, None, True

    def lesen(self, a):
        return self.austausch(lambda hw, pc: I.leseanfrage(a, hw, pc))

    @staticmethod
    def schreibpaket(a, roh):
        if a[:2] not in ((0, 0), (7, 14), (5, 0), (5, 1), (5, 2), (5, 3), (5, 24)) and a not in (
            (11, 26, 0, 4),
            (11, 26, 0, 5),
        ):
            raise ValueError("nicht erlaubt")
        if a[0] == 5 and a[2] not in (0, 1):  # nur Eingangs-EQ, nie die Box-EQs der Ausgaenge
            raise ValueError("Ausgangs-EQ ist gesperrt")

        def bauen(hw, pc):
            k = (
                b"\x05DDJ"
                + I.maskieren(bytes((4, 6 + len(roh)) + a) + roh)
                + bytes((253, hw, 255, pc))
            )
            return k + bytes((I.xor(k, 170),))

        return bauen

    def schreiben(self, p):
        a, t = self.adr[p], uhr()
        soll = self.soll[p]
        fmt, teiler = I.FORMATE[a[1]]
        self.austausch(self.schreibpaket(a, struct.pack(fmt, int(round(soll * teiler)))))
        while uhr() - t < 0.4:
            w = self.lesen(a)
            if a in w:
                self.ist[p] = self.zahl(a, w[a])
                if self.gleich(p, self.ist[p], soll):
                    return self.ergebnis(p, True, round((uhr() - t) * 1000))
            if self.soll[p] != soll:  # Regler wurde weitergezogen: gleich den neuesten Wert senden
                return None
        return self.ergebnis(p, False, 0)

    @staticmethod
    def zahl(a, b):
        fmt, teiler = I.FORMATE[a[1]]
        return struct.unpack(fmt, b)[0] / teiler

    def lauf(self):
        i = 0
        while not self.ende:
            if self.leih:  # das Setup arbeitet gerade mit diesem Amp
                self.link.zu()
                self.frei.set()
                time.sleep(0.05)
                continue
            try:
                if not self.bereit:
                    self.einrichten()
                if self.preset != self.preset_da:
                    self.bereit = False
                    continue
                if self.befehl:
                    n, self.befehl = self.befehl, None
                    if n == 4:
                        self.standby_vorbereiten()
                        continue
                    self.power(n)
                if self.ein_seit and not self.hoch and uhr() - self.ein_seit >= HOCH_S:
                    self.hochgefahren()
                offen = self.offen()
                if offen:
                    p = offen[0]
                    if self.bestaetigt.get(p) == self.soll.get(p):
                        # Wert war schon da und ist jetzt anders: Preset und Standby frisch lesen, den Wert zweimal (der erste kann alt sein)
                        self.alle_lesen([(9, 16, 0, 0), (13, 35, 0, 0)])
                        if self.preset != self.preset_da or self.standby:
                            continue
                        startet = self.ein_seit and uhr() - self.ein_seit < HOCH_S + 2
                        if not startet and self.regie and not self.regie.sperre:
                            for _ in range(2):
                                w = self.alle_lesen([self.adr[p]])
                            self.ist[p] = self.zahl(self.adr[p], w[self.adr[p]])
                            if self.von_aussen(p) and not self.gleich(p, self.ist[p], self.soll[p]):
                                self.uebernehmen(p)
                            continue
                    self.schreiben(p)
                    continue
                i += 1
                if self.ein_seit and uhr() - self.ein_seit < OFFEN_S and i % 10 == 0:
                    p, a = "mute/%d" % (i // 10 % 2), self.adr["mute/%d" % (i // 10 % 2)]
                    self.ist[p] = self.zahl(a, self.alle_lesen([a])[a])
                elif self.ein_seit and uhr() - self.ein_seit >= OFFEN_S:
                    self.ein_seit = (
                        None  # letzte Sicherheit: Mute noch einmal senden, wenn stumm gewuenscht
                    )
                    with self.schloss:
                        for p in ("mute/0", "mute/1"):
                            if self.soll.get(p):
                                self.ist[p], self.versuche[p] = None, 0
                                self.bestaetigt.pop(p, None)
                elif i % 8 == 0:
                    p, a = self.reihe[i // 8 % len(self.reihe)]
                    for x, b in self.lesen(a).items():
                        for p, a in self.reihe:
                            if a == x:
                                self.ist[p] = self.zahl(a, b)
                else:
                    self.lesen(self.info[i // 5 % len(self.info)])
                time.sleep(0.01)
            except (
                Exception,
                SystemExit,
            ) as f:  # der Ablauf darf nie sterben, Fehler stehen in der Anzeige
                self.fehler = str(f) or type(f).__name__
                if "timed out" in self.fehler or "keine Verbindung" in self.fehler:
                    self.fehler += " - ist der IPD schon mit einem anderen Programm verbunden (z. B. IntelliDrive)?"
                self.link.zu()
                self.bereit = False
                time.sleep(1)
        self.link.zu()
        self.frei.set()


class Cvr(Amp):
    typ, kanaele = "CVR", 4
    PARAM = {
        "gain": (-80, 0, 1),
        "mute": (0, 1, 0),
        "eqdb": (-12, 12, 1),
        "eqhz": (20, 20000, 0),
        "eqq": (0.4, 25, 1),
        "eqtyp": (-11, 10, 0),
        "einaus": (0, 1, 0),
    }  # einaus/k: Eingangs-EQ von Eingang k umgangen
    CODE = {
        "einaus": (0x24, 0, 0, "B"),
        "gain": (0x09, 0, 0, "<f"),
        "mute": (0x0A, 0, 1, "B"),
        "eqdb": (0x1F, 0, 0, "<f"),
        "eqhz": (0x20, 0, 0, "<f"),
        "eqq": (0x22, 0, 0, "<f"),
        "eqtyp": (0x1E, 0, 0, "b"),
    }

    @staticmethod
    def gleich(p, a, b):
        return a is not None and struct.pack("<f", a) == struct.pack(
            "<f", b
        )  # CVR rechnet mit float32: bitgenau vergleichen

    def paket(self, p, wert):
        n, k, *i = p.split("/")
        fc, segment, flag, fmt = self.CODE[n]
        if i:
            segment = self.baender[int(k)][int(i[0])]
        roh = struct.pack(
            fmt, wert if "f" in fmt else (1 - int(wert) if n == "mute" else int(wert))
        )  # CVR: 1 = offen
        m = bytes([0x55, fc, 0x01, int(k), segment, 0, 0, 0, 0, flag]) + roh
        m += struct.pack(">H", len(m) + 3)
        m += bytes([sum(m) & 255])
        return struct.pack("<HhBhBBB", 0xD903, 0, 1, len(m), 1, 0, 0) + m

    def werte_aus(self, d, e, roh):
        neu = {}
        for k, x in enumerate(e["kanaele"]):
            neu.update(
                {
                    "gain/%d" % k: struct.unpack_from("<f", d, 36 + 515 * k + 369)[0],
                    "mute/%d" % k: 1 - x["mute_out"],
                    "einaus/%d" % k: int(bool(x["in_bypass"])),
                }
            )
            for i, b in enumerate(self.baender[k]):
                typ, db, hz, q, _ = roh[k][b]
                neu.update(
                    {
                        "eqdb/%d/%d" % (k, i): db,
                        "eqhz/%d/%d" % (k, i): hz,
                        "eqq/%d/%d" % (k, i): q,
                        "eqtyp/%d/%d" % (k, i): typ,
                    }
                )
        return neu

    def einlesen(self, v):
        n = v.frage(self.ip, 0x1B, warten=0.6, versuche=2)
        e = C.einstellungen(n["daten"]) if n else {}
        if "kanaele" not in e:
            return False
        szene = e.get("szene") or "-"
        d, roh = n["daten"], {}
        for k, x in enumerate(e["kanaele"]):
            # ungerundet aus den Rohdaten, damit das Zurueckstellen bitgenau ist
            roh[k] = [struct.unpack_from("<b3fB", d, 36 + 515 * k + 85 + 14 * b) for b in range(10)]
            if any(abs(r[2] - y["freq"]) > 0.1 for r, y in zip(roh[k], x["filter_in"])):
                raise ValueError("Aufbau der CVR-Daten unbekannt")
        speist = {q[0] for k in range(4) for q in self.weg(d, k)["q"]}
        zu = [str(k + 1) for k, x in enumerate(e["kanaele"]) if x["in_bypass"] and k in speist]
        self.eq_aus = (
            ("Eingangs-EQ aus (Eingang %s), Gruppen-EQ wirkt dort nicht" % ", ".join(zu))
            if zu
            else ""
        )
        # "(M)" vor dem Namen heisst nur: geaendert (auch durch uns), kein neues Preset
        if (
            self.baender
            and szene not in (self.preset, "(M)" + self.preset)
            and not self.nur_umbenannt(self.werte_aus(d, e, roh))
        ):
            self.baender = {}
            self.preset = szene
            self.preset_neu()
        self.preset = szene
        if not self.baender:
            self.karte_setzen(
                {
                    k: [
                        b
                        for b in range(8, 0, -1)
                        if roh[k][b][4] == 0
                        and (roh[k][b][0] == -1 or (roh[k][b][0] == 0 and roh[k][b][1] == 0))
                    ]
                    for k in roh
                }
            )
        neu = self.werte_aus(d, e, roh)
        with self.schloss:
            self.ist = neu
        # umgangene Eingangs-EQ samt den Filtern des Presets, die beim Einschalten mitwirken wuerden (ohne die Baender der Gruppe)
        self.mess["ein_aus"] = [
            [
                {
                    "hz": round(r[2], 1),
                    "db": round(r[1], 1),
                    "art": "Hochpass" if b == 0 else "Tiefpass" if b == 9 else "",
                }
                for b, r in enumerate(roh[k])
                if r[0] >= 0
                and (b in (0, 9) or r[0] not in (0, 1, 2) or abs(r[1]) >= 0.05)
                and not (
                    b in self.baender.get(k, [])
                    and "eqdb/%d/%d" % (k, self.baender[k].index(b)) in self.soll
                )
            ]
            if e["kanaele"][k]["in_bypass"] and k in speist
            else None
            for k in range(4)
        ]
        self.standby = bool((e.get("geraet") or {}).get("standby"))
        self.mess["limit"] = [x["rms"]["schwelle"] for x in e["kanaele"]]
        self.mess["rms_ms"] = [struct.unpack_from("<h", d, 36 + 515 * k + 59)[0] for k in range(4)]
        self.mess["amp_gain"] = [
            round(g, 1) for g in struct.unpack_from("<4f", d, 36 + 515 * 4 + 120)
        ]  # Endstufen-Gain, braucht die Eingangsanzeige
        self.mess["peak"] = [x["peak"]["schwelle"] for x in e["kanaele"]]
        self.mess["kanalname"] = [x["name"] for x in e["kanaele"]]
        self.mess["weg"] = [self.weg(d, k) for k in range(4)]
        self.sub = [x["sub"] for x in self.mess["weg"]]
        return True

    @staticmethod
    def weg(d, k):
        """Welche Eingaenge den Kanal speisen, mit welcher Verstaerkung (ohne EQ), und ob er ein Subweg ist."""
        o = 36 + 515 * k
        plus = (
            struct.unpack_from("<f", d, 36 + 515 * 4 + 120 + 4 * k)[0]
            + struct.unpack_from("<f", d, o + 44)[0]
            + struct.unpack_from("<f", d, o + 369)[0]
        )
        q = []
        for i in range(4):
            db, an = struct.unpack_from("<fB", d, o + 24 + 5 * i)
            if an and db > -60:
                q.append([i, round(db + plus, 2), round(db, 2)])
        typ, _, hz = struct.unpack_from("<b2f", d, o + 226 + 14 * 9)
        return {"q": q, "sub": typ >= 0 and hz < 400}


def cvr_lauf(amps, zugang, halt):
    """Alle CVR in einem Ablauf ueber den gemeinsamen Zugang. amps() liefert die aktuelle Liste."""
    while not halt.is_set():
        try:
            v = zugang()
        except SystemExit as f:
            for a in amps():
                a.fehler = str(f)
            halt.wait(2)
            continue
        for a in amps():
            try:
                if a.leih:
                    a.frei.set()
                    continue
                if uhr() < getattr(
                    a, "pause", 0
                ):  # nicht da: nur alle 3 s nachsehen, sonst bremst er die anderen
                    continue
                cvr_runde(a, v)
            except (
                Exception,
                SystemExit,
            ) as f:  # der Ablauf darf nie sterben, Fehler stehen in der Anzeige
                a.fehler, a.pause = str(f) or type(f).__name__, uhr() + 1
        time.sleep(0.02)


def cvr_runde(a, v):
    if a.name == "?":
        n = v.frage(a.ip, 0x00, warten=0.3, versuche=1)
        if not n:
            a.fehler, a.pause = "keine Antwort", uhr() + 3
            return
        a.name = C.grunddaten(n["daten"]).get("name", "?")
        a.gelesen = uhr() if a.einlesen(v) else 0
    n = v.frage(a.ip, 0x06, warten=0.25, versuche=2)
    if not n:
        a.fehler = "keine Antwort"
        if uhr() - a.letzte > 3:
            a.name_alt, a.name, a.pause = a.name, "?", uhr() + 3
        return
    m = C.messwerte(n["daten"])
    a.mess.update(
        ein=m["eingang_v"],
        aus=m["ausgang_v"],
        strom=m["ausgang_a"],
        red=m["begrenzung_db"],
        temp=m["temperatur_c"],
        zustand=m["zustand"],
        clip=m["eingang_clip"],
    )
    a.gemessen()
    if not a.gelesen:  # nach einem Auftrag des Setups erst neu einlesen
        a.gelesen = uhr() if a.einlesen(v) else 0
        return
    offen = a.offen()
    for p in [p for p in offen if a.von_aussen(p)]:
        a.uebernehmen(p)
        offen.remove(p)
    if offen:
        t, ziel = uhr(), {p: a.soll[p] for p in offen[:12]}
        for p, w in ziel.items():
            if a.leih:
                return
            v.senden(a.ip, a.paket(p, w))
            time.sleep(0.003)
        time.sleep(0.01)
        a.einlesen(v)
        for p, w in ziel.items():
            if a.soll.get(p) == w:
                a.ergebnis(p, a.gleich(p, a.ist.get(p), w), round((uhr() - t) * 1000))
        a.gelesen = uhr()
    elif uhr() - a.gelesen > 1.0:
        a.einlesen(v)
        a.gelesen = uhr()


def aufzeichnen(amps, regie, ordner, halt):
    """Jede Sekunde Pegel, Temperatur und Zustand als CSV, dazu Meldungen bei Limiter, Schutz und Ausfall."""
    while not amps():
        if halt.wait(1.0):
            return
    pfad = os.path.join(ordner, "messwerte_%s.csv" % time.strftime("%y%m%d_%H%M%S"))
    lage, limit = {}, {}
    with open(pfad, "w", encoding="utf-8") as f:
        f.write(
            "Zeit;Amp;Eingang max (CVR V, IPD dB);Eingang Mittel V;Ausgang max;Ausgang effektiv je Sekunde V;Limiter max dB;Strom max A;V x A max;V x A Mittel;Dauer 30 s V;Temperatur;Standby;Fehler\n"
        )
        while not halt.wait(1.0):
            regie.schreiben()
            for a in list(amps()):
                if a.leih:
                    continue
                x = a.stand()
                m, weg = x["mess"], x["alter_ms"] is None or x["alter_ms"] > 1500
                li = lambda v: " ".join(str(y).replace(".", ",") for y in v or [])
                sek = a.sekunde()
                a.merken(sek, m, weg)
                if weg and x["alter_ms"] is None:  # noch nie da gewesen: keine leeren Zeilen
                    continue
                f.write(
                    ";".join(
                        [
                            time.strftime("%H:%M:%S"),
                            a.anzeige(),
                            *sek,
                            li(m.get("temp")),
                            "1" if x["standby"] else "0",
                            (x["fehler"] or "").replace(";", ","),
                        ]
                    )
                    + "\n"
                )
                neu = {"weg": weg, "schutz": bool(m.get("schutz"))}
                alt = lage.get(a, {"weg": weg, "schutz": False})
                if neu["weg"] != alt["weg"]:
                    regie.notiz(
                        "%s: %s" % (a.anzeige(), "keine Daten mehr" if weg else "wieder da")
                    )
                if neu["schutz"] != alt["schutz"]:
                    regie.notiz(
                        "%s: Schutzschaltung %s"
                        % (a.anzeige(), "AKTIV" if neu["schutz"] else "wieder aus")
                    )
                lage[a] = neu
                for k, r in enumerate(m.get("red") or []):
                    n = limit.get((a, k), 0) + 1 if abs(r) >= 3 and not weg else 0
                    if n == 3:
                        regie.notiz(
                            "%s Kanal %d: Limiter seit 3 s über 3 dB" % (a.anzeige(), k + 1)
                        )
                    limit[(a, k)] = n
            f.flush()
