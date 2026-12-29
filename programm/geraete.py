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
"""geraete.py 0.2 - Presets in CVR und IPD uebertragen und zurueckholen. Jeder Wert wird zurueckgelesen.

Gesendet werden nur: Abfragen, die Felder aus formate.CVR bzw. formate.IPD_ADR, Preset laden und speichern.
Nicht vorhanden und nicht baubar: alles loeschen, Firmware, Netzwerk, Passwoerter.
Ablauf jeder Uebertragung: Stand sichern -> Ausgaenge stumm -> schreiben -> alles zuruecklesen und vergleichen -> Mute wie gewuenscht.
"""

import base64
import json
import math
import os
import re
import struct
import threading
import time

import cvr_lesen as C
import ipd_lesen as L
from ampcontrol.errors import UserError as PresetError
from ampcontrol.formats import cvr, ipd, library
from ipd_link import Link

VERSION = "0.2"
HIER = os.path.dirname(os.path.abspath(__file__))
SICHER = os.path.join(os.environ.get("AMPSTEUERUNG_DATEN") or HIER, "daten", "sicherung")
PORTS = {
    "ipd": L.TCP_PORT,
    "pc": C.PC_PORT,
    "cvr": C.AMP_PORT,
    "ansage": True,
}  # Simulator stellt hier um
PAUSE = {"ipd": 3.0, "cvr": 5.0}
VERBINDEN = lambda: C.Verbindung(PORTS["pc"], amp_port=PORTS["cvr"])  # noqa: E731  das Hauptprogramm setzt hier den gemeinsamen Zugang ein


class Fehler(PresetError, RuntimeError):
    pass


def sichern(ip, d, grund):
    os.makedirs(SICHER, exist_ok=True)
    n = "%s_%s_%s_%s.json" % (
        time.strftime("%y%m%d_%H%M%S"),
        d["amp"],
        ip.replace(".", "-"),
        re.sub(r"[^\w-]", "_", grund)[:40],
    )
    with open(os.path.join(SICHER, n), "wb") as f:
        f.write(library.write_own_format(d))
    return n


# ---------- CVR ----------
def geraetename(n, laenge):
    n = n.strip()
    if not 1 <= len(n) <= laenge or not all(32 <= ord(x) < 127 for x in n):
        raise Fehler("Gerätename: 1 bis %d Zeichen, ohne Umlaute" % laenge)
    return n.encode("ascii").ljust(laenge, b" " if laenge == 16 else b"\0")


class Cvr:
    typ, plaetze = "CVR", 40

    def __init__(self, ip, melden=lambda *a: None):
        self.ip, self.melden = ip, melden
        try:
            self.v = VERBINDEN()
        except SystemExit as f:
            raise Fehler(str(f))

    def zu(self):
        getattr(self.v, "zu", None) and self.v.zu() or hasattr(self.v, "s") and self.v.s.close()

    @staticmethod
    def rahmen(fc, k, seg, flag, roh, steuer=1):
        m = bytes([0x55, fc, steuer, k, seg, 0, 0, 0, 0, flag]) + roh
        m += struct.pack(">H", len(m) + 3)
        m += bytes([sum(m) & 255])
        return (
            struct.pack("<HhBhBBB", 0xD903, 0, 1, len(m), 1, 0, 0) + m
        )  # Paketzahl immer 1, nie 0

    def senden(self, p):
        try:
            self.v.senden(self.ip, p)
        except SystemExit as f:
            raise Fehler(str(f))

    def lesen(self):
        for _ in range(4):
            n = self.v.frage(self.ip, 0x1B, warten=1.5, versuche=2)
            if n and len(n["daten"]) == cvr.SYNC_SIZE:
                return n["daten"]
        raise Fehler("CVR %s antwortet nicht. Eingeschaltet? CVR-Software geschlossen?" % self.ip)

    def dokument(self):
        d = cvr.read_preset(self.lesen())
        d["aus_amp"] = self.ip
        return d

    def _paket(self, feld, k, w):
        o, fmt, fc, seg, flag = cvr.FIELDS[feld]
        return self.rahmen(
            fc, k, seg, flag, struct.pack(fmt, *(w if isinstance(w, tuple) else (w,)))
        )

    def _abweichung(self, b, soll):
        return [
            (k, f)
            for k, x in enumerate(soll)
            for f, w in x.items()
            if not cvr.is_same_value(f, cvr.read_raw(b, f, k), w)
        ]

    def _setzen(self, soll, text):
        """soll: je Kanal {feld: wert}. Sendet nur Unterschiede und liest nach jeder Runde alles zurueck."""
        b, erste = self.lesen(), None
        for runde in range(8):
            u = self._abweichung(b, soll)
            erste = len(u) if erste is None else erste
            if not u:
                return b, erste
            self.melden("%s: noch %d Werte" % (text, len(u)), 1 - len(u) / max(1, erste))
            u.sort(
                key=lambda x: x[1].startswith("rms")
            )  # Hoechstwert RMS haengt am Peak: Peak zuerst
            for i, (k, f) in enumerate(u):
                self.senden(self._paket(f, k, soll[k][f]))
                time.sleep(0.004)
                if i % 12 == 11:
                    time.sleep(0.02)
            time.sleep(0.05 + 0.1 * runde)
            b = self.lesen()
        raise Fehler(
            "Diese Werte nimmt die CVR nicht an: "
            + ", ".join("Kanal %d %s" % (k + 1, f) for k, f in self._abweichung(b, soll)[:8])
        )

    def nicht_moeglich(self, d, b):
        """Unterschiede in Feldern, fuer die es keinen erprobten Schreibbefehl gibt."""
        basis = base64.b64decode(d["basis"])
        return [
            "Kanal %d %s" % (k + 1, n)
            for k in range(4)
            for n, (o, fmt) in cvr.READ_ONLY_FIELDS.items()
            if struct.unpack_from(fmt, basis, cvr.CHANNELS_OFFSET + cvr.CHANNEL_SIZE * k + o)
            != struct.unpack_from(fmt, b, cvr.CHANNELS_OFFSET + cvr.CHANNEL_SIZE * k + o)
        ]

    def uebertragen(self, d, mute="vorher"):
        """mute: vorher | stumm | preset. Liefert Bericht."""
        soll = [cvr.channel_values(x, k) for k, x in enumerate(d["kanaele"])]
        vorher = self.lesen()
        warn = self.nicht_moeglich(d, vorher)
        datei = sichern(self.ip, cvr.read_preset(vorher), "vor_Uebertragung")
        alt = [cvr.read_raw(vorher, "open", k) for k in range(4)]
        ziel = {"vorher": alt, "stumm": [0] * 4, "preset": [x["open"] for x in soll]}[mute]
        for x in soll:
            x["open"] = 0
        self.melden("Ausgänge stumm", 0)
        self._setzen([{"open": 0}] * 4, "Stumm schalten")
        b, n = self._setzen(soll, "Schreiben")
        self._setzen([{"open": m} for m in ziel], "Mute")
        b = self.lesen()
        for x, m in zip(soll, ziel):
            x["open"] = m
        u = self._abweichung(b, soll)
        if u:
            raise Fehler(
                "Nach dem Schreiben weichen %d Werte ab. Der Stand von vorher liegt in sicherung/%s"
                % (len(u), datei)
            )
        return {
            "geschrieben": n,
            "geprueft": sum(len(x) for x in soll),
            "sicherung": datei,
            "offen": [bool(m) for m in ziel],
            "warnungen": ["%s konnte ich nicht übertragen" % w for w in warn],
        }

    def aktiv(self):
        m = re.search(
            r"#(\d\d)\.", C.text(self.lesen()[cvr.PRESET_NAME_OFFSET : cvr.PRESET_NAME_OFFSET + 32])
        )
        return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 40 else None

    def _frage(self, fc, laenge=1):
        for _ in range(4):
            self.senden(self.rahmen(fc, 0, 0, 0, b"", C.ABFRAGE))
            for ip, m in self.v.empfangen(time.time() + 1):
                try:
                    n = C.nachricht_pruefen(m)
                except ValueError:
                    continue
                if ip == self.ip and n["fc"] == fc and len(n["daten"]) >= laenge:
                    return n["daten"]
        raise Fehler("Die CVR antwortet nicht auf die Abfrage 0x%02X" % fc)

    def _strom_lesen(self):
        return self._frage(0x0F)[-1] == 0

    def geraet(self, name=None, sperre=None):
        """Geraetename (0x3C, 32 Byte) und Sperre der Bedienung am Geraet (0x11), beides laut Herstellerprotokoll. None = nur lesen."""
        roh = None if name is None else geraetename(name, 32)
        for _ in range(4):
            g = C.grunddaten(self._frage(0, 64))
            zu = self._frage(0x11)[0] != 0
            a, b = (
                roh is not None and g["name"] != name.strip(),
                sperre is not None and zu != sperre,
            )
            if not a and not b:
                return {"name": g["name"], "sperre": zu, "an": self._strom_lesen()}
            if a:
                self.senden(self.rahmen(0x3C, 0, 0, 0, roh))
            if b:
                self.senden(self.rahmen(0x11, 0, 0, 0, bytes([int(sperre)])))
            time.sleep(PAUSE["cvr"] / 10)
        raise Fehler(
            "Die CVR hat %s nicht übernommen"
            % (" und ".join(["den Namen"] * a + ["die Sperre"] * b))
        )

    def strom(self, an=None):
        """Ein oder Standby (0x0F, am Geraet geprueft 24.12.2026: 1 = Standby, Netzwerk bleibt an). Danach stumm."""
        if an is not None and an != self._strom_lesen():
            self._setzen([{"open": 0}] * 4, "Stumm schalten")
            for _ in range(
                4
            ):  # UDP: ein Paket kann verloren gehen, der Befehl darf mehrfach kommen
                self.senden(self.rahmen(0x0F, 0, 0, 0, bytes([int(not an)])))
                time.sleep(
                    PAUSE["cvr"] * (1 if an else 0.3)
                )  # nach dem Wecken meldet sie rund 4 s lang Fehler
                if self._strom_lesen() == an:
                    break
            else:
                raise Fehler("Die CVR hat nicht geschaltet")
            self._setzen([{"open": 0}] * 4, "Stumm schalten")
        return {"an": self._strom_lesen()}

    # Presetplaetze: Modus 0 Namen, 1 speichern, 2 laden. Modus 3 (alles loeschen) laesst sich nicht bauen.
    def _platz(self, modus, platz=1, name=b""):
        if (
            modus not in (0, 1, 2)
            or type(platz) is not int
            or not 1 <= platz <= 40
            or (modus == 1 and not 1 <= len(name) <= 28)
        ):
            raise Fehler("Platzbefehl nicht erlaubt")
        return self.rahmen(
            0x3B,
            0,
            0,
            0,
            bytes([modus, platz - 1]) + name.ljust(32, b"\0"),
            1 if modus else C.ABFRAGE,
        )

    def namen(self):
        for _ in range(3):
            self.senden(self._platz(0))
            for ip, m in self.v.empfangen(time.time() + 2):
                try:
                    n = C.nachricht_pruefen(m)
                except ValueError:
                    continue
                d = n["daten"]
                if ip == self.ip and n["fc"] == 0x3B and len(d) >= 1280:
                    r = [C.text(d[i : i + 32]) for i in range(len(d) % 32, len(d), 32)]
                    if len(r) == 40:
                        return ["" if x.lower() == "leer" else x for x in r]
        raise Fehler("Die CVR liefert ihre Platznamen nicht")

    def laden(self, platz, mute="vorher"):
        """Platz laden. ACHTUNG: Die CVR oeffnet dabei die Ausgaenge so, wie es im Platz gespeichert ist."""
        alt = [cvr.read_raw(self.lesen(), "open", k) for k in range(4)]
        for _ in range(3):
            self.melden("Platz %d laden" % platz, 0.3)
            self.senden(self._platz(2, platz))
            list(self.v.empfangen(time.time() + PAUSE["cvr"]))
            b = self.lesen()
            if C.text(b[cvr.PRESET_NAME_OFFSET : cvr.PRESET_NAME_OFFSET + 32]).startswith(
                "#%02d." % platz
            ):
                break
        else:
            raise Fehler("Platz %d wurde nicht geladen" % platz)
        d = cvr.read_preset(b)
        if mute != "preset":
            self._setzen([{"open": m if mute == "vorher" else 0} for m in alt], "Mute")
        d["aus_amp"] = self.ip
        return d

    def speichern(self, d, platz, name, ueberschreiben=None):
        name_b = name.encode("cp1252", "replace")
        if not 1 <= len(name_b) <= 24:
            raise Fehler("Name: 1 bis 24 Zeichen")
        vor = self.namen()
        if vor[platz - 1] and vor[platz - 1] != ueberschreiben:
            raise Fehler("Platz %d ist belegt: „%s“" % (platz, vor[platz - 1]))
        gesichert = None
        if vor[platz - 1]:  # alten Inhalt erst als Datei sichern
            gesichert = sichern(
                self.ip, self.laden(platz, "stumm"), "Platz%02d_%s" % (platz, vor[platz - 1])
            )
        r = self.uebertragen(d, "stumm")
        soll = [{"open": int(bool(x["offen"]))} for x in d["kanaele"]]
        self.melden("Speichern auf Platz %d" % platz, 0.9)
        self._setzen(soll, "Mute fürs Speichern")
        self.senden(self._platz(1, platz, name_b))
        list(self.v.empfangen(time.time() + PAUSE["cvr"]))
        nach = self.namen()
        self._setzen([{"open": 0}] * 4, "Stumm schalten")
        fremd = [i + 1 for i in range(40) if i != platz - 1 and vor[i] != nach[i]]
        if nach[platz - 1] != name or fremd:
            raise Fehler(
                "Speichern nicht bestätigt: Platz %d heißt „%s“%s"
                % (platz, nach[platz - 1], ", verändert auch %s" % fremd if fremd else "")
            )
        # Gegenprobe: Platz neu laden und alles vergleichen
        b = self.laden(platz, "preset")
        ist = base64.b64decode(b["basis"])
        w = [cvr.channel_values(x, k) for k, x in enumerate(d["kanaele"])]
        self._setzen([{"open": 0}] * 4, "Stumm schalten")
        u = self._abweichung(ist, w)
        if u:
            raise Fehler(
                "Der Platz enthält andere Werte als das Preset: "
                + ", ".join("Kanal %d %s" % (k + 1, f) for k, f in u[:6])
            )
        return {**r, "platz": platz, "name": name, "alt": gesichert, "offen": [False] * 4}


LIVE_FELD = re.compile(r"(in|out)[1-8]_(type|hz|db|q)|in_bypass|delay|input_delay|trim|open")
LIVE_SCHRITT = (
    6.01  # wird ein einzelner Schritt lauter als das (dB, Trim und EQ), fragt die Seite nach
)


def _betrag(typ, f, hz, db, q):
    """Ein EQ-Band der CVR in dB (48 kHz, am Geraet gemessen)."""
    if typ < 0 or cvr.EQ_TYPES[typ].startswith("Allpass"):
        return 0.0
    w, w0 = 2 * math.pi * f / 48000, 2 * math.pi * hz / 48000
    A, c, s, z = 10 ** (db / 40), math.cos(w0), math.sin(w0), complex(math.cos(w), -math.sin(w))
    if cvr.EQ_TYPES[typ] == "Glocke":
        a = s / 2 / max(0.05, q)
        o, u = (1 + a * A, -2 * c, 1 - a * A), (1 + a / A, -2 * c, 1 - a / A)
    else:
        k = 1 if cvr.EQ_TYPES[typ] == "Low Shelf" else -1
        t = math.sqrt(A) * s * math.sqrt(max(0, (A + 1 / A) * (1 / max(0.05, q) - 1) + 2))
        o = (
            A * (A + 1 - k * (A - 1) * c + t),
            k * 2 * A * (A - 1 - k * (A + 1) * c),
            A * (A + 1 - k * (A - 1) * c - t),
        )
        u = (
            A + 1 + k * (A - 1) * c + t,
            -k * 2 * (A - 1 + k * (A + 1) * c),
            A + 1 + k * (A - 1) * c - t,
        )
    return 20 * math.log10(
        max(1e-6, abs(o[0] + o[1] * z + o[2] * z * z))
        / max(1e-9, abs(u[0] + u[1] * z + u[2] * z * z))
    )


def lauter(a, n, k):
    """Groesste Anhebung (dB, Hz) zwischen 20 Hz und 20 kHz an Ausgang k, wenn die CVR von a auf n wechselt. Eingangs-EQ sitzt vor der Matrix. Faengt auch
    ausgeschaltete oder verschobene Absenkungen und das Umgehen des Eingangs-EQ."""

    def eq(x, s, f):
        return (
            0
            if x[s + "_bypass"]
            else sum(
                _betrag(
                    x["%s%d_type" % (s, b)],
                    f,
                    x["%s%d_hz" % (s, b)],
                    x["%s%d_db" % (s, b)],
                    x["%s%d_q" % (s, b)],
                )
                for b in range(1, 9)
            )
        )

    def summe(w, f):
        x = w[k]
        an = [q for q in range(4) if x["mix%d" % q][1]] or [k]
        return (
            x["trim"]
            + eq(x, "out", f)
            + 20 * math.log10(sum(10 ** ((x["mix%d" % q][0] + eq(w[q], "in", f)) / 20) for q in an))
        )

    fs = {20 * 2 ** (i / 12) for i in range(120)} | {
        x["%s%d_hz" % (s, b)]
        for w in (a, n)
        for x in w
        for s in ("in", "out")
        for b in range(1, 9)
        if 20 <= x["%s%d_hz" % (s, b)] <= 20000
    }
    d = [(summe(n, f) - summe(a, f), f) for f in fs]
    hoch = max(d)
    return hoch[0], (
        hoch[1] if hoch[0] - min(d)[0] > 0.1 else 0
    )  # ueberall gleich viel: keine Frequenz nennen


class LiveCvr:
    """Dauerverbindung zu einer CVR: Messwerte lesen, EQ, Delay, Trim und Mute sofort setzen. Ohne Stummschalten, nur einzelne Werte."""

    def __init__(self, ip):
        self.ip, self.lock, self.ende = ip, threading.RLock(), False
        self.a = Cvr(ip)
        try:
            b = self.a.lesen()
        except BaseException:
            self.a.zu()
            raise
        self.anfang = self.doc = cvr.read_preset(b)
        self.vorher_geaendert = (
            bytes(b[cvr.PRESET_NAME_OFFSET : cvr.PRESET_NAME_OFFSET + 3]) == b"(M)"
        )
        self.sicherung = sichern(ip, self.doc, "vor_Live")
        self.nr, self.preset, self.mess, self.fehler, self.zeit, self.gefragt = (
            1,
            1,
            None,
            "",
            time.time(),
            time.time(),
        )
        self.faden = threading.Thread(target=self._lauf, daemon=True)
        self.faden.start()

    def _lauf(self):
        voll = time.time()
        while (
            not self.ende and time.time() - self.gefragt < 120
        ):  # keine Seite mehr offen: Verbindung freigeben
            try:
                with self.lock:
                    n = self.a.v.frage(self.ip, 0x06, warten=0.4, versuche=1)
                    if n and len(n["daten"]) >= 92:
                        self.mess, self.zeit, self.fehler = C.messwerte(n["daten"]), time.time(), ""
                    elif time.time() - self.zeit > 3:
                        self.fehler = "Die CVR antwortet nicht"
                    if time.time() - voll > 2:
                        self._abgleich()
                        voll = time.time()
            except (Fehler, PresetError, OSError, SystemExit, ValueError, struct.error) as f:
                self.fehler = str(f) or type(f).__name__
                time.sleep(0.5)
            time.sleep(0.12)
        self.ende = True
        with self.lock:
            self.a.zu()

    @staticmethod
    def _werte(d):
        return [cvr.channel_values(x, k, False) for k, x in enumerate(d["kanaele"])]

    def _abgleich(self, b=None):
        """Am Geraet oder von anderer Seite geaendert? Dann gilt der Stand des Geraets."""
        b = b or self.a.lesen()
        if self.a._abweichung(b, self._werte(self.doc)):
            neu = cvr.read_preset(b)
            if neu["name"][:20] != self.doc["name"][:20]:
                self.preset += 1
                self.anfang = neu
            self.doc = neu
            self.nr += 1

    def setzen(self, d, nr, ja=False):
        if self.ende:
            raise Fehler("Live ist beendet")
        with self.lock:
            if nr != self.nr:
                raise Fehler("Am Amp wurde inzwischen etwas geändert, ich zeige den neuen Stand")
            alt, neu = self._werte(self.doc), self._werte(d)
            u = [
                (k, f)
                for k in range(4)
                for f in neu[k]
                if not cvr.is_same_value(f, alt[k][f], neu[k][f])
            ]
            verboten = sorted({f for _, f in u if not LIVE_FELD.fullmatch(f)})
            if verboten:
                raise Fehler(
                    "Live gehen nur EQ, Delay, Trim und Mute, nicht: " + ", ".join(verboten[:4])
                )
            if u and not ja:
                hoch = [(k, *lauter(alt, neu, k)) for k in range(4)]
                hoch = [
                    "Kanal %d wird %.0f dB lauter" % (k + 1, p)
                    + (
                        " (bei %s)"
                        % (
                            "%.0f Hz" % f
                            if f < 1000
                            else ("%.1f kHz" % (f / 1000)).replace(".", ",")
                        )
                        if f
                        else ""
                    )
                    for k, p, f in hoch
                    if p > LIVE_SCHRITT
                ]
                if hoch:
                    raise Fehler("LAUTER|" + "\n".join(hoch))
            if not u:
                return self.nr
            b = self.a.lesen()
            if self.a._abweichung(b, [{f: alt[k][f] for kk, f in u if kk == k} for k in range(4)]):
                self._abgleich(b)
                raise Fehler("Am Amp wurde inzwischen etwas geändert, ich zeige den neuen Stand")

            def rang(x):  # Band erst fertig einstellen, dann einschalten; zuerst ausschalten
                k, f = x
                if f == "open":
                    return 0 if not neu[k][f] else 9
                if f.endswith("_type") or f == "in_bypass":
                    an = neu[k][f] >= 0 if f != "in_bypass" else not neu[k][f]
                    return 8 if an else 1
                return 5 if f.endswith("_db") else 4

            offen = sorted(u, key=rang)
            for runde in range(8):
                for k, f in offen:
                    self.a.senden(self.a._paket(f, k, neu[k][f]))
                    time.sleep(0.004)
                time.sleep(0.02 + 0.05 * runde)
                b = self.a.lesen()
                offen = sorted(
                    self.a._abweichung(
                        b, [{f: neu[k][f] for kk, f in u if kk == k} for k in range(4)]
                    ),
                    key=rang,
                )
                if not offen:
                    self.doc = {**cvr.read_preset(b), "name": self.doc["name"]}
                    self.nr += 1
                    return self.nr
            self._abgleich(b)
            raise Fehler("Die CVR hat nicht alles angenommen, ich zeige den Stand im Amp")

    def stand(self):
        self.gefragt = time.time()
        return {
            "aktiv": not self.ende,
            "ip": self.ip,
            "nr": self.nr,
            "preset": self.preset,
            "mess": self.mess,
            "alter": round(time.time() - self.zeit, 1),
            "fehler": self.fehler,
        }

    def dokument(self):
        self.gefragt = time.time()
        with self.lock:
            return {
                "nr": self.nr,
                "preset": self.preset,
                "doc": self.doc,
                "anfang": self.anfang,
                "ip": self.ip,
                "sicherung": self.sicherung,
                "vorher_geaendert": self.vorher_geaendert,
            }

    def stop(self):
        self.ende = True
        self.faden.join(6)


# ---------- IPD ----------
NUMMER, NAME, LADEN, SPEICHERN, RECHTE, STATUS = (
    (9, 18, 0, 0),
    (9, 16, 0, 0),
    (11, 26, 0, 1),
    (11, 26, 0, 2),
    (13, 30, 0, 0),
    (13, 35, 0, 0),
)
GERAETENAME = (13, 16, 0, 0)
STANDBY, EIN = (11, 26, 0, 4), (11, 26, 0, 5)
MUTE = ((7, 14, 128, 0), (7, 14, 129, 0))


class Ipd:
    typ, plaetze = "IPD", 100

    def __init__(self, ip, melden=lambda *a: None):
        self.ip, self.melden = ip, melden
        self.k = Link(ip, PORTS["ipd"], PORTS["ansage"], pause=0.01)

    def zu(self):
        self.k.zu()

    def aktiv(self):
        n = struct.unpack(">L", self.frisch(NUMMER))[0]
        return n if 1 <= n <= 100 else None

    @staticmethod
    def paket(a, r):
        if not (
            a in ipd.PRESET_ADDRESSES
            and len(r) == struct.calcsize(L.FORMATE[a[1]][0])
            or a in (LADEN, SPEICHERN, STANDBY, EIN)
            and r in (b"\0", b"\1")
            or a in (NAME, GERAETENAME)
            and len(r) == 16
            or a == NUMMER
            and 1 <= struct.unpack(">L", r)[0] <= 100
        ):
            raise Fehler("IPD: Befehl nicht erlaubt %s" % (a,))

        def bauen(hw, pc):
            k = (
                b"\x05DDJ"
                + L.maskieren(bytes((4, 6 + len(r)) + tuple(a)) + r)
                + bytes((253, hw, 255, pc))
            )
            return k + bytes((L.xor(k, 170),))

        return bauen

    def strom(self, an=None):
        """Ein oder Standby. Der IPD merkt sich "stumm" erst, wenn rund 9 s keine Verbindung bestand (gemessen 23.12.2026)."""
        ist = not self.frisch(STATUS)[-1] & 4
        if an is None or an == ist:
            return {"an": ist}
        if an:
            self.sende(EIN, b"\1")
            time.sleep(PAUSE["ipd"] / 3)
            self.sende(EIN, b"\0")
            time.sleep(PAUSE["ipd"] / 2)
        else:
            self._setzen({a: b"\1" for a in MUTE}, "Stumm schalten")
            self.k.zu()
            for i in range(12):
                self.melden("Der IPD merkt sich „stumm“, noch %d s" % (12 - i), i / 12)
                time.sleep(PAUSE["ipd"] / 3)
            try:
                self.sende(STANDBY, b"\1")
            except (
                Fehler,
                OSError,
            ):  # er schaltet manchmal, ohne zu bestaetigen: neu verbinden und nachsehen
                self.k.zu()
        for _ in range(8):
            time.sleep(PAUSE["ipd"] / 2)
            try:
                if (not self.frisch(STATUS)[-1] & 4) == an:
                    break
            except (Fehler, OSError):
                self.k.zu()
        else:
            raise Fehler("Der IPD hat nicht geschaltet")
        if an:
            self._setzen({a: b"\1" for a in MUTE}, "Stumm schalten")
        return {"an": an}

    def geraet(self, name=None, sperre=None):
        """Geraetename. Die Sperre am IPD laesst sich nur mit dessen Passwort wieder oeffnen, deshalb hier nicht enthalten."""
        if sperre is not None:
            raise Fehler("Die Sperre am IPD ist hier nicht eingebaut")
        roh = None if name is None else geraetename(name, 16)
        for _ in range(4):
            ist = self.frisch(GERAETENAME).split(b"\0")[0].decode("latin1").strip()
            if roh is None or ist == name.strip():
                return {"name": ist, "sperre": None, "an": not self.frisch(STATUS)[-1] & 4}
            self.sende(GERAETENAME, roh)
        raise Fehler(
            "Der IPD hat den Namen nicht übernommen (vielleicht fehlt ihm gerade das Recht dazu)"
        )

    def _netz(self, f, *a):
        try:
            return f(*a)
        except OSError as x:
            raise Fehler(
                "IPD %s: %s. IntelliDrive und Amp Live geschlossen? Der IPD nimmt nur eine Verbindung an."
                % (self.ip, x)
            )

    def lies(self, adressen, text=None):
        adressen, w = list(adressen), {}
        for i in range(0, len(adressen), 40):
            for versuch in range(
                4
            ):  # bleibt ein Wert aus, hilft neu verbinden (am Geraet beobachtet)
                try:
                    w.update(
                        self.k.lesen(adressen[i : i + 40], 20)
                    )  # der IPD braucht oft 4 bis 7 Runden (REVIEW gemessen)
                    break
                except OSError as f:
                    self.k.zu()
                    if versuch == 3:
                        raise Fehler(
                            "IPD %s: %s. IntelliDrive und Amp Live geschlossen? Der IPD nimmt nur eine Verbindung an."
                            % (self.ip, f)
                        )
                    time.sleep(0.5)
            if text:
                self.melden(text, (i + 40) / len(adressen))
        return w

    def frisch(self, a):
        for _ in range(3):  # Antworten kommen teils einen Rahmen spaeter
            w = self.lies([a])[a]
            time.sleep(0.02)
        return w

    def sende(self, a, r):
        if a in (LADEN, SPEICHERN, STANDBY, EIN):  # nie doppelt schicken
            return self._netz(self.k.sicher, self.paket(a, r))
        for versuch in range(3):
            try:
                return self.k.sicher(self.paket(a, r))
            except OSError:
                self.k.zu()
                time.sleep(0.5)
        return self._netz(self.k.sicher, self.paket(a, r))

    def alles(self, text="Lesen"):
        self.frisch(NUMMER)
        return self.lies(ipd.PRESET_ADDRESSES, text)

    def dokument(self):
        return self._dok(self.alles())

    def _dok(self, w):
        d = ipd.create_preset(
            {a: ipd.decode_value(a, r) for a, r in w.items()}, self.name(0) or "IPD", ""
        )
        d["aus_amp"] = self.ip
        return d

    def name(self, platz):
        return self.frisch((9, 16, platz, 0)).split(b"\0")[0].decode("latin1").strip()

    def namen(self):
        w = self.lies([(9, 16, i, 0) for i in range(1, 101)], "Platznamen")
        n = [w[(9, 16, i, 0)].split(b"\0")[0].decode("latin1").strip() for i in range(1, 101)]
        return ["" if x == "Empty" else x for x in n]

    def _setzen(self, soll, text, ist=None):
        """soll {adresse: bytes}: Unterschiede schreiben, dann ALLES aus soll zuruecklesen, hoechstens 5 Runden.
        ist: schon bekannter Stand, spart das erste Lesen. Rueckgabe erst, wenn der Amp jeden Wert bestaetigt hat."""
        ist, erste = dict(ist) if ist else self.lies(soll), None
        for runde in range(6):
            u = [a for a in soll if ist[a] != soll[a]]
            erste = len(u) if erste is None else erste
            if not u and (runde or ist is not None and erste == 0):
                return erste
            for i, a in enumerate(u):
                self.sende(a, soll[a])
                if i % 10 == 0:
                    self.melden("%s: noch %d Werte" % (text, len(u) - i), i / len(u))
            self.frisch(NUMMER)  # veraltete Antworten durchspuelen
            ist = self.lies(soll, text + ": Kontrolle" if len(soll) > 40 else None)
        nach = ipd.NAME_BY_ADDRESS
        raise Fehler(
            "Diese Werte nimmt der IPD nicht an: "
            + ", ".join(nach[a] for a in soll if ist[a] != soll[a])[:300]
        )

    def pruefen(self, zum_speichern=False):
        s = self.frisch(STATUS)
        if s[-1] & 4:
            raise Fehler("Der IPD ist im Standby. Bitte erst einschalten.")
        r = self.frisch(RECHTE)[-1]
        if not r & 2 or (zum_speichern and not r & 8):
            raise Fehler(
                "Das geladene IPD-Preset ist gesperrt. Bitte ein offenes Preset laden; die Sperre umgehe ich nicht."
            )

    def _schreiben(self, d, ist):
        """ist: eben gelesener Stand {adresse: bytes}. Am Ende ist jeder Wert zurueckgelesen, die Ausgaenge sind stumm."""
        soll = ipd.encode_preset(d)
        for a in MUTE:
            soll[a] = b"\1"
        self.melden("Ausgänge stumm", 0)
        self._setzen({a: b"\1" for a in MUTE}, "Stumm schalten")
        self._setzen(
            {a: b"\0" for a in ipd.LINK_ADDRESSES}, "Kopplung lösen"
        )  # sonst schreibt Kanal A in Kanal B
        ist = {**ist, **{a: b"\1" for a in MUTE}, **{a: b"\0" for a in ipd.LINK_ADDRESSES}}
        for runde in range(6):
            u = [a for a in soll if ist[a] != soll[a]]
            if not runde:
                n = len([a for a in u if a not in ipd.LINK_ADDRESSES])
            elif not u:
                return n, len(soll)
            if runde and any(a not in ipd.LINK_ADDRESSES for a in u):
                self._setzen({a: b"\0" for a in ipd.LINK_ADDRESSES}, "Kopplung lösen")
                u = list(dict.fromkeys(u + list(ipd.LINK_ADDRESSES)))
            u.sort(key=lambda a: a in ipd.LINK_ADDRESSES)  # Kopplung zuletzt
            for i, a in enumerate(u):
                self.sende(a, soll[a])
                if i % 10 == 0:
                    self.melden("Schreiben: noch %d Werte" % (len(u) - i), i / len(u))
            self.frisch(NUMMER)
            ist = self.lies(soll, "Kontrolle")
        nach = ipd.NAME_BY_ADDRESS
        raise Fehler(
            "Diese Werte nimmt der IPD nicht an: "
            + ", ".join(nach[a] for a in soll if ist[a] != soll[a])[:300]
        )

    def uebertragen(self, d, mute="vorher"):
        d, hinweise = ipd.without_link(d), []
        self.pruefen()
        ist = self.alles("Stand sichern")
        vorher = self._dok(ist)
        datei = sichern(self.ip, vorher, "vor_Uebertragung")
        n, alle = self._schreiben(d, ist)
        offen = {
            "vorher": [k["offen"] for k in vorher["kanaele"]],
            "stumm": [False] * 2,
            "preset": [k["offen"] for k in d["kanaele"]],
        }[mute]
        self._setzen({a: bytes((int(not o),)) for a, o in zip(MUTE, offen)}, "Mute")
        return {
            "geschrieben": n,
            "geprueft": alle,
            "sicherung": datei,
            "offen": offen,
            "warnungen": hinweise,
        }

    def laden(self, platz, mute="vorher"):
        """Platz laden. ACHTUNG: Der IPD kann dabei kurz offen sein."""
        name = self.name(platz)
        alt = self.lies(MUTE)
        if mute != "preset":
            try:
                self._setzen({a: b"\1" for a in MUTE}, "Stumm schalten")
            except Fehler:
                pass  # gesperrtes Preset geladen: Mute geht nicht, Laden schon
        self.melden("Platz %d laden" % platz, 0.3)
        for _ in range(8):
            self.sende(NUMMER, struct.pack(">L", platz))
            if self.frisch(NUMMER) == struct.pack(">L", platz):
                break
        else:
            raise Fehler("Der IPD übernimmt die Platznummer nicht")
        self.sende(LADEN, b"\1")
        time.sleep(PAUSE["ipd"])
        self.sende(LADEN, b"\0")
        time.sleep(PAUSE["ipd"] / 3)
        if self.name(0) != (
            "Factory Default" if name == "Empty" else name
        ):  # leere Plaetze melden sich so (am Geraet beobachtet)
            raise Fehler("Nach dem Laden heißt das Preset „%s“ statt „%s“" % (self.name(0), name))
        d = self.dokument()
        if mute != "preset":
            try:
                self._setzen({a: alt[a] if mute == "vorher" else b"\1" for a in MUTE}, "Mute")
            except Fehler:
                pass  # gesperrtes Preset: Mute bleibt, wie es im Platz steht
        return d

    def speichern(self, d, platz, name, ueberschreiben=None):
        nb = name.encode("ascii", "replace")
        if not 1 <= len(nb) <= 16 or b"?" in nb:
            raise Fehler("Name: 1 bis 16 Zeichen, ohne Umlaute")
        d, hinweise = ipd.without_link(d), []
        vor = self.namen()
        if vor[platz - 1] and vor[platz - 1] != ueberschreiben:
            raise Fehler("Platz %d ist belegt: „%s“" % (platz, vor[platz - 1]))
        self.pruefen()
        alt = self.laden(platz, "stumm")  # der IPD speichert nur auf den geladenen Platz
        gesichert = (
            sichern(self.ip, alt, "Platz%03d_%s" % (platz, vor[platz - 1]))
            if vor[platz - 1]
            else None
        )
        self.pruefen(True)
        n, alle = self._schreiben(d, ipd.encode_preset(alt))
        self._setzen(
            {a: bytes((int(not k["offen"]),)) for a, k in zip(MUTE, d["kanaele"])},
            "Mute fürs Speichern",
        )
        for _ in range(8):
            self.sende(NAME, nb.ljust(16))
            if self.name(0) == name:
                break
        if self.frisch(NUMMER) != struct.pack(">L", platz):
            raise Fehler("Die Platznummer stimmt nicht mehr, nichts gespeichert")
        self.melden("Speichern auf Platz %d" % platz, 0.9)
        self.sende(SPEICHERN, b"\1")
        time.sleep(PAUSE["ipd"])
        self.sende(SPEICHERN, b"\0")
        time.sleep(PAUSE["ipd"] / 3)
        self._setzen({a: b"\1" for a in MUTE}, "Stumm schalten")
        nach = self.namen()
        fremd = [i + 1 for i in range(100) if i != platz - 1 and vor[i] != nach[i]]
        if nach[platz - 1] != name or fremd:
            raise Fehler(
                "Speichern nicht bestätigt: Platz %d heißt „%s“%s"
                % (platz, nach[platz - 1], ", verändert auch %s" % fremd if fremd else "")
            )
        ist = ipd.encode_preset(self.laden(platz, "preset"))
        self._setzen({a: b"\1" for a in MUTE}, "Stumm schalten")
        u = [a for a, r in ipd.encode_preset(d).items() if ist[a] != r]
        if u:
            raise Fehler("Der Platz enthält %d andere Werte als das Preset" % len(u))
        return {
            "geschrieben": n,
            "geprueft": alle,
            "sicherung": gesichert,
            "alt": gesichert,
            "platz": platz,
            "name": name,
            "offen": [False] * 2,
            "warnungen": hinweise,
        }


def amp_sichern(a, ordner, plaetze=None):
    """Alle belegten Plaetze eines Amps in eine Datei. Der Amp laedt dafuer jeden Platz und ist danach stumm."""
    namen, d = a.namen(), {}
    ziel = plaetze or [i + 1 for i, n in enumerate(namen) if n]
    lage, melden, fehler, folge = a.dokument(), a.melden, [], 0
    start = a.aktiv()
    for i, p in enumerate(ziel):
        melden("Platz %d %s (%d von %d)" % (p, namen[p - 1], i + 1, len(ziel)), i / len(ziel))
        a.melden = lambda *x: None
        try:
            x = a.laden(p, "stumm")
            x["name"] = namen[p - 1]
            d[str(p)] = x
            folge = 0
        except (Fehler, PresetError, OSError, SystemExit, ValueError, struct.error, KeyError) as f:
            fehler.append("Platz %d: %s" % (p, f))
            folge += 1
        a.melden = melden
        if folge == 3:
            fehler.append("Nach drei Fehlern hintereinander abgebrochen")
            break
    melden("Vorherigen Stand zurück", 0.99)
    try:
        if start:  # sonst zeigt der Amp auf den zuletzt gelesenen Platz (REVIEW)
            a.laden(start, "stumm")
        a.uebertragen(lage, "stumm")
    except Fehler as f:
        fehler.append("Vorheriger Stand: %s" % f)
    os.makedirs(ordner, exist_ok=True)
    n = "%s_%s_%s.json" % (a.typ, a.ip.replace(".", "-"), time.strftime("%y%m%d_%H%M%S"))
    with open(os.path.join(ordner, n), "w", encoding="utf-8") as f:
        json.dump(
            {
                "format": library.BACKUP_FORMAT,
                "amp": a.typ,
                "ip": a.ip,
                "zeit": time.strftime("%Y-%m-%d %H:%M"),
                "plaetze": d,
            },
            f,
            ensure_ascii=False,
        )
    return {"datei": n, "anzahl": len(d), "fehler": fehler}


def amp_zurueck(a, inhalt, plaetze):
    """Ausgewaehlte Plaetze aus einer Sicherung auf den Amp schreiben. Vorhandenes wird vorher je Platz gesichert."""
    if inhalt["amp"] != a.typ:
        raise Fehler("Die Sicherung stammt von einem %s" % inhalt["amp"])
    melden, gut, fehler = a.melden, [], []
    for i, p in enumerate(plaetze):
        x = inhalt["plaetze"][str(p)]
        melden("Platz %d %s (%d von %d)" % (p, x["name"], i + 1, len(plaetze)), i / len(plaetze))
        a.melden = lambda *y: None
        try:
            a.speichern(x, p, x["name"][: 16 if a.typ == "IPD" else 24], a.namen()[p - 1] or None)
            gut.append(p)
        except (Fehler, PresetError, OSError, SystemExit) as f:
            fehler.append("Platz %d: %s" % (p, f))
        a.melden = melden
    return {"gut": gut, "fehler": fehler}


def suchen(fest=()):
    """Amps im Netz. fest: zusaetzliche IP-Adressen als ('CVR'|'IPD', ip)."""
    r = []
    if PORTS["ansage"]:
        try:
            r += [
                {"amp": "IPD", "ip": ip, "name": x.get("name", "")}
                for ip, x in sorted(L.suchen(4).items())
                if x.get("typ_bekannt")
            ]
        except (OSError, SystemExit) as f:
            r.append({"fehler": str(f)})
    try:
        v = C.Verbindung(PORTS["pc"], amp_port=PORTS["cvr"])
        try:
            z = C.suchziele() if PORTS["ansage"] else tuple(ip for t, ip in fest if t == "CVR")
            r += [
                {"amp": "CVR", "ip": ip, "name": x.get("name", "")}
                for ip, x in sorted(C.suchen(v, ziele=z).items())
            ]
        finally:
            v.s.close()
    except (SystemExit, OSError) as f:
        r.append({"fehler": str(f)})
    da = {(x.get("amp"), x.get("ip")) for x in r}
    return r + [{"amp": t, "ip": ip, "name": ""} for t, ip in fest if (t, ip) not in da]


KLASSE = {"CVR": Cvr, "IPD": Ipd}


def ausfuehren(typ, ip, was, melden=lambda *a: None, **p):
    a = KLASSE[typ](ip, melden)
    try:
        return was(a, **p) if callable(was) else getattr(a, was)(**p)
    except (OSError, SystemExit) as f:
        raise Fehler("%s %s: %s" % (typ, ip, f))
    finally:
        a.zu()
