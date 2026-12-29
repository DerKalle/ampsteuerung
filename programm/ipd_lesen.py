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
"""ipd_lesen.py 0.4 - liest Lab.gruppen IPD1200/IPD2400 aus. NUR LESEN.

Das Programm kann ausschliesslich Leseanfragen erzeugen. Es stellt nichts um,
laedt und speichert keine Presets und fragt keine Passwoerter ab.
Python 3.8+, keine Zusatzpakete, Linux und Windows. IntelliDrive vorher beenden.

  python3 ipd_lesen.py suchen
  python3 ipd_lesen.py lesen 192.168.1.20        (oder: lesen alle)
  python3 ipd_lesen.py vergleich a.json b.json
"""

import argparse
import datetime
import json
import re
import socket
import struct
import sys
import time

VERSION = "0.5"
UDP_PORT, TCP_PORT = 50674, 50675
MASKE = bytes(
    (
        233,
        45,
        98,
        215,
        123,
        42,
        99,
        23,
        178,
        132,
        200,
        150,
        100,
        50,
        77,
        43,
        54,
        90,
        31,
        43,
        123,
        234,
        211,
        177,
        65,
        133,
        3,
        64,
        23,
        83,
        251,
        1,
    )
)
TYPEN = {(27, 0, 1): "IPD1200/2400"}
OP_ENDE, OP_LESEN, OP_ANTWORT, OP_PRUEFSUMME = 0, 3, 5, 9
OP_PEGEL = (1, 2, 7, 8, 11)

# Kanaele: Eingaenge 0/1, Ausgaenge 128/129
KANAELE = {0: "Eingang 1", 1: "Eingang 2", 128: "Ausgang 1", 129: "Ausgang 2"}
FLANKEN = {
    0x00: "Butterworth 6",
    0x10: "Bessel 6",
    0x01: "Butterworth 12",
    0x11: "Bessel 12",
    0x21: "Linkwitz-Riley 12",
    0x02: "Butterworth 18",
    0x12: "Bessel 18",
    0x03: "Butterworth 24",
    0x13: "Bessel 24",
    0x23: "Linkwitz-Riley 24",
}
EQTYPEN = {
    128: "Bell",
    129: "Notch",
    130: "Allpass",
    131: "Low Shelf",
    132: "High Shelf",
    133: "Bandpass",
    134: "Hochpass",
    136: "Tiefpass",
}
# Feldnummer: (Binaerformat, Teiler)
FORMATE = {
    0: (">h", 100),
    1: (">H", 1),
    2: (">H", 10),
    3: ("B", 1),
    4: (">h", 100),
    5: (">h", 1),
    6: (">h", 1),
    7: (">h", 1),
    8: (">L", 1000),
    14: ("B", 1),
    15: ("B", 1),
    16: ("16s", 1),
    18: (">L", 1),
    24: ("B", 1),
    25: ("B", 1),
    27: (">h", 10),
    33: (">L", 1),
    35: (">L", 1),
    36: (">L", 1),
}


def parameterliste(presetnamen=True):
    """Name -> Adresse (Block, Feld, Kanal, Nummer)."""
    p = {
        "Geraet/Name": (13, 16, 0, 0),
        "Geraet/Firmware": (13, 33, 0, 0),
        "Geraet/Statusbits": (13, 35, 0, 0),
        "Preset/Nummer": (9, 18, 0, 0),
        "Preset/Name": (9, 16, 0, 0),
        "Preset/Konfiguration": (9, 36, 0, 0),
        "Kopplung/Eingaenge": (10, 25, 0, 2),
        "Kopplung/Ausgaenge": (10, 25, 128, 2),
    }
    for k in (0, 1):
        for n in range(4):
            p[f"Mixer {'AB'[k]}{n + 1}/Pegel dB"] = (1, 0, k, n)
            p[f"Mixer {'AB'[k]}{n + 1}/Ein"] = (1, 24, k, n)
    for k, name in KANAELE.items():
        for feld, (block, nr) in {
            "Name": (14, 16),
            "Gain dB": (0, 0),
            "Mute": (7, 14),
            "Polaritaet gedreht": (8, 15),
            "Delay ms": (2, 8),
            "Hochpass/Hz": (4, 1),
            "Hochpass/Typ": (4, 3),
            "Hochpass/Ein": (4, 24),
            "Tiefpass/Hz": (3, 1),
            "Tiefpass/Typ": (3, 3),
            "Tiefpass/Ein": (3, 24),
            "Limiter/Schwelle dB": (6, 4),
            "Limiter/Release": (6, 6),
            "Kompressor/Schwelle dB": (12, 4),
            "Kompressor/Ratio": (12, 27),
            "Kompressor/Attack": (12, 5),
            "Kompressor/Hold": (12, 7),
            "Kompressor/Release": (12, 6),
            "Kompressor/Gain dB": (12, 0),
        }.items():
            p[f"{name}/{feld}"] = (block, nr, k, 0)
        for b in range(10):
            for feld, nr in {"Typ": 3, "Hz": 1, "Q": 2, "dB": 0, "Ein": 24}.items():
                p[f"{name}/EQ {b + 1}/{feld}"] = (5, nr, k, b)
    if presetnamen:
        for i in range(1, 101):
            p[f"Presetplatz/{i:03d}"] = (9, 16, i, 0)
    return p


def maskieren(b):
    return bytes(x ^ MASKE[i % 32] for i, x in enumerate(b))


def xor(b, start):
    for x in b:
        start ^= x
    return start


def leseanfrage(adresse, hw_id, pc_id):
    """Einziger Paketbauer im Programm. Der Befehlscode ist fest auf Lesen gesetzt."""
    k = (
        b"\x05DDJ"
        + maskieren(bytes((OP_LESEN, 7) + tuple(adresse)) + b"j")
        + bytes((253, hw_id, 255, pc_id))
    )
    return k + bytes((xor(k, 170),))


class Rahmenfehler(ValueError):
    pass


def rahmen_lesen(r):
    """Zerlegt einen vollstaendigen Rahmen in (hw_id, {adresse: bytes})."""
    if len(r) < 10 or r[:2] != b"DD" or r[2:3] not in b"AN" or r[-1:] != b"Q":
        raise Rahmenfehler("kein Datenrahmen")
    hw_id, roh = r[-2], r[3:-3]
    if roh[:2] == b"\0\0":
        return hw_id, {}
    d = bytearray(maskieren(roh))
    if d[0] == 233:  # erstes Byte kam als 0 an: Befehlscode aus dem Zusammenhang ergaenzen
        d[0] = OP_PRUEFSUMME if d[1] == 213 else OP_ANTWORT
        ziel = d[1]
        if d[0] == OP_ANTWORT and ziel < len(d):
            d[0] = {2: 1, 8: 7}.get(d[ziel], OP_ANTWORT)
    werte, pos = {}, 0
    while pos + 1 < len(d):
        op, n = d[pos], d[pos + 1]
        if op == OP_PRUEFSUMME:
            if xor(d[:pos], 213) != n:
                raise Rahmenfehler("Pruefsumme falsch")
            return hw_id, werte
        if op == OP_ENDE or (op != OP_ANTWORT and op not in OP_PEGEL) or n < 3 or pos + n > len(d):
            break
        if op in OP_PEGEL:
            werte[(op,)] = bytes(d[pos + 2 : pos + n])  # Pegel: je Kanal ein int8 in dB
        if op == OP_ANTWORT and n > 6:
            werte[tuple(d[pos + 2 : pos + 6])] = bytes(d[pos + 6 : pos + n])
        pos += n
    raise Rahmenfehler("Rahmen unvollstaendig oder ohne Pruefsumme")


class Puffer:
    """Schneidet den TCP-Strom in Rahmen (meist 42 Byte, laengere sind moeglich)."""

    def __init__(self):
        self.b = b""
        self.defekt = 0

    def rahmen(self):
        while True:
            i = self.b.find(b"DD")
            if i < 0:
                self.b = self.b[-1:]
                return
            self.b = self.b[i:]
            if self.b[2:3] and self.b[2:3] not in b"AN":
                if len(self.b) < 42:
                    return
                self.b = self.b[2:]
                continue
            kandidaten = [
                n
                for n in [42] + list(range(43, len(self.b) + 1))
                if n <= len(self.b) and self.b[n - 1 : n] == b"Q"
            ]
            for n in kandidaten:
                try:
                    e = rahmen_lesen(self.b[:n])
                except Rahmenfehler:
                    continue
                self.b = self.b[n:]
                yield e
                break
            else:
                weiter = self.b.find(b"DD", 42)
                if weiter < 0 and len(self.b) < 1500:
                    return
                self.defekt += 1
                self.b = self.b[weiter if weiter > 0 else 2 :]


def ansage_lesen(d):
    """UDP-Rundruf eines Amps."""
    if len(d) < 42 or d[:3] != b"DDB" or d[41:42] != b"Q":
        return None
    mac = re.search(rb"[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5}", d[3:24])
    return {
        "mac": mac.group().decode() if mac else d[5:22].decode("latin1").strip(),
        "typ": TYPEN.get(tuple(d[33:36]), "unbekannt " + ".".join(map(str, d[33:36]))),
        "typ_bekannt": tuple(d[33:36]) in TYPEN,
        "hardware": ".".join(map(str, d[22:25])),
        "interface": ".".join(map(str, d[25:28])),
        "hw_id": d[40],
    }


def suchen(dauer, nur_ip=None, port=UDP_PORT):
    gefunden = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    # Windows laesst mit SO_REUSEADDR zwei Programme auf denselben Port: dort exklusiv oeffnen
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("", port))
    except OSError as f:
        s.close()
        sys.exit(f"UDP-Port {port} ist belegt - laeuft IntelliDrive noch? ({f})")
    ende = time.monotonic() + dauer
    with s:
        while time.monotonic() < ende:
            s.settimeout(max(0.01, ende - time.monotonic()))
            try:
                d, (ip, _) = s.recvfrom(2048)
            except socket.timeout:
                break
            except OSError:
                continue
            a = ansage_lesen(d)
            if a:
                gefunden[ip] = a
                if ip == nur_ip:
                    break
    return gefunden


class Leser:
    def __init__(self, ip, hw_id=0, port=TCP_PORT, pc_id=1):
        self.log, self.ok, self.t0 = [], False, time.monotonic()
        self.s = socket.create_connection((ip, port), timeout=3)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.p, self.hw_id, self.pc_id = Puffer(), hw_id, pc_id
        self.letzte = time.monotonic()

    def zu(self):
        self.s.close()

    def _notiz(self, was, b):
        """Rohdaten bis zur ersten gueltigen Antwort merken (nur fuer die Fehlersuche)."""
        if not self.ok and len(self.log) < 60:
            self.log.append([round(time.monotonic() - self.t0, 3), was, b.hex()])

    def _austausch(self, adresse):
        anfrage = leseanfrage(adresse, self.hw_id, self.pc_id)
        for _ in range(10):
            self.s.sendall(anfrage)
            self._notiz("gesendet", anfrage)
            bis = time.monotonic() + 0.3
            while (rest := bis - time.monotonic()) > 0:
                self.s.settimeout(rest)
                try:
                    d = self.s.recv(4096)
                except socket.timeout:
                    break
                if not d:
                    raise ConnectionError("Amp hat die Verbindung geschlossen")
                self._notiz("empfangen", d)
                self.p.b += d
                werte, da = {}, False
                for self.hw_id, w in self.p.rahmen():
                    werte.update(w)
                    da = True
                if da:
                    self.ok = True
                    self.pc_id = self.pc_id % 254 + 1
                    return werte
        raise ConnectionError("Amp antwortet nicht")

    def alle(self, adressen, runden=25, fortschritt=None):
        """Fragt reihum, bis jede Adresse frisch beantwortet ist. Liefert (werte, fehlende)."""
        offen, werte = list(dict.fromkeys(adressen)), {}
        gesamt = len(offen)
        for _ in range(runden):
            for a in list(offen):
                if a in werte:
                    continue
                for k, v in self._austausch(a).items():
                    if k in offen:
                        werte[k] = v
                if fortschritt:
                    fortschritt(len(werte), gesamt)
            offen = [a for a in offen if a not in werte]
            if not offen:
                break
        return werte, offen


def wert(adresse, b):
    fmt, teiler = FORMATE[adresse[1]]
    if struct.calcsize(fmt) != len(b):
        return "? " + b.hex()
    v = struct.unpack(fmt, b)[0]
    if fmt == "16s":
        return v.split(b"\0")[0].decode("latin1").rstrip()
    if adresse[1] == 33:
        return f"{v >> 16}.{v >> 8 & 255}.{v & 255}"
    if adresse[1] == 3:
        return (EQTYPEN if adresse[0] == 5 else FLANKEN).get(v, f"? {v}")
    return round(v / teiler, 3) if teiler > 1 else v


def zustand(bits):
    """Statusbits im Klartext (Bedeutung aus IntelliDrive, Standby am 22.12. am echten Amp bestaetigt)."""
    t = ["STANDBY" if bits & 0x04 else "eingeschaltet"]
    t += [
        n
        for m, n in (
            (0x20, "SCHUTZSCHALTUNG"),
            (0x02, "Speichertest fehlgeschlagen"),
            (0x200, "Preset geaendert"),
        )
        if bits & m
    ]
    return ", ".join(t + ([] if bits & 1 else ["startet noch"]))


def balken(n, gesamt):
    if sys.stderr.isatty():
        print(f"\r  {n}/{gesamt} Werte", end="", file=sys.stderr, flush=True)


def verbinden(ip, hw_id, port, protokoll, versuche=4, ansage=True):
    """Verbindet und wartet auf die erste gueltige Antwort. Vor jedem Versuch wird die
    laufende Nummer des Amps frisch aus seinem Rundruf geholt; jeder Versuch beginnt mit
    einer anderen eigenen Nummer, damit der Amp ihn nicht fuer eine Wiederholung haelt."""
    fehler = None
    for v in range(versuche):
        if ansage:
            hw_id = suchen(4, ip).get(ip, {}).get("hw_id", hw_id)
        eintrag = {"versuch": v + 1, "hw_id": hw_id, "pc_id": 1 + 60 * v}
        protokoll.append(eintrag)
        leser = None
        try:
            leser = Leser(ip, hw_id, port, 1 + 60 * v)
            leser._austausch((13, 16, 0, 0))
            return leser
        except OSError as f:
            fehler = f
            eintrag["fehler"] = str(f)
            if leser:
                eintrag["rohdaten"] = leser.log
                leser.zu()
            print(f"{ip}: Versuch {v + 1} von {versuche}: {f}", file=sys.stderr)
            time.sleep(1.5)
    raise ConnectionError(f"{fehler} (nach {versuche} Versuchen)")


def amp_lesen(ip, hw_id, namen, port=TCP_PORT, protokoll=None, ansage=True):
    liste = parameterliste(namen)
    protokoll = [] if protokoll is None else protokoll
    leser = verbinden(ip, hw_id, port, protokoll, ansage=ansage)
    try:
        a, fehlt = leser.alle(liste.values(), fortschritt=balken)
        # zweiter, unabhaengiger Durchgang: bestaetigt jeden Wert
        b, fehlt2 = leser.alle([x for x in liste.values() if x in a], fortschritt=balken)
    finally:
        leser.zu()
        if sys.stderr.isatty():
            print(file=sys.stderr)
    fehlt = set(fehlt) | set(fehlt2)
    erg = {
        "programm": f"ipd_lesen {VERSION}",
        "zeit": datetime.datetime.now().isoformat(timespec="seconds"),
        "ip": ip,
        "werte": {n: wert(k, a[k]) for n, k in liste.items() if k in a},
        "roh": {n: a[k].hex() for n, k in liste.items() if k in a},
        "ohne_antwort": [n for n, k in liste.items() if k in fehlt],
        "instabil": {
            n: [str(wert(k, a[k])), str(wert(k, b[k]))]
            for n, k in liste.items()
            if k in a and k in b and a[k] != b[k]
        },
        "defekte_pakete": leser.p.defekt,
        "verbindungsversuche": len(protokoll),
    }
    return erg


def uebersicht(e):
    w = e["werte"]
    print(f"\n{e['ip']}  {w.get('Geraet/Name', '?')}  Firmware {w.get('Geraet/Firmware', '?')}")
    if "Geraet/Statusbits" in w:
        print(f"  Zustand: {zustand(w['Geraet/Statusbits'])}")
    print(f"  Preset {w.get('Preset/Nummer', '?')}: {w.get('Preset/Name', '?')}")
    for k in KANAELE.values():
        g = lambda f: w.get(f"{k}/{f}", "?")
        print(
            f"  {k}: {g('Gain dB')} dB, Delay {g('Delay ms')} ms, Mute {g('Mute')}, gedreht {g('Polaritaet gedreht')}"
        )
        for f in ("Hochpass", "Tiefpass"):
            if g(f + "/Ein") not in (0, "?"):
                print(f"    {f} {g(f + '/Hz')} Hz {g(f + '/Typ')} dB/Okt")
        for b in range(1, 11):
            if g(f"EQ {b}/Ein") not in (0, "?"):
                print(
                    f"    EQ {b}: {g(f'EQ {b}/Typ')} {g(f'EQ {b}/Hz')} Hz, {g(f'EQ {b}/dB')} dB, Q {g(f'EQ {b}/Q')}"
                )
        s = g("Limiter/Schwelle dB")
        if k.startswith("Ausgang") and isinstance(s, (int, float)):
            print(f"    Limiter {s} dB = {10 ** (s / 20):.1f} V eff")
    print(
        f"  {len(w)} Werte zweimal gelesen, {len(e['instabil'])} unterschiedlich, "
        f"{len(e['ohne_antwort'])} ohne Antwort, {e['defekte_pakete']} defekte Pakete"
    )
    for n, (x, y) in e["instabil"].items():
        print(f"    unterschiedlich: {n}: {x} / {y}")
    if e["ohne_antwort"]:
        print(
            "    ohne Antwort: "
            + ", ".join(e["ohne_antwort"][:12])
            + (" ..." if len(e["ohne_antwort"]) > 12 else "")
        )


def vergleich(a, b):
    """Unterschiede zweier Auslesungen, ohne reine Geraetedaten."""
    x, y = a["werte"], b["werte"]
    egal = ("Geraet/", "Presetplatz/")
    return [
        (n, x.get(n, "fehlt"), y.get(n, "fehlt"))
        for n in dict.fromkeys(list(x) + list(y))
        if not n.startswith(egal) and x.get(n) != y.get(n)
    ]


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    u = p.add_subparsers(dest="befehl", required=True)
    s = u.add_parser("suchen", help="Amps im Netz anzeigen")
    s.add_argument("--dauer", type=float, default=6)
    s = u.add_parser("lesen", help="alle Einstellungen lesen und als JSON sichern")
    s.add_argument("ip", help="IP-Adresse oder 'alle'")
    s.add_argument("--dauer", type=float, default=6)
    s.add_argument("--ohne-presetnamen", action="store_true")
    s = u.add_parser("vergleich", help="zwei gesicherte Dateien vergleichen")
    s.add_argument("a")
    s.add_argument("b")
    o = p.parse_args()
    if o.befehl == "vergleich":
        with open(o.a, encoding="utf-8") as f, open(o.b, encoding="utf-8") as g:
            d = vergleich(json.load(f), json.load(g))
        for n, x, y in d:
            print(f"{n}: {x}  |  {y}")
        print(f"{len(d)} Unterschiede")
        return 0
    alle = o.befehl == "suchen" or o.ip == "alle"
    amps = suchen(o.dauer, None if alle else o.ip)
    if alle:
        for ip, a in sorted(amps.items()):
            print(f"{ip:15}  {a['typ']}  Interface {a['interface']}  {a['mac']}")
        if not amps:
            print(
                "Kein Amp gefunden. Gleiches Netz? IntelliDrive beendet? Firewall fuer UDP 50674 offen?"
            )
            return 1
        if o.befehl == "suchen":
            return 0
    ziele = [ip for ip, a in sorted(amps.items()) if a["typ_bekannt"]] if alle else [o.ip]
    fehler = 0
    for ip in ziele:
        if ip in amps and not amps[ip]["typ_bekannt"]:
            print(f"{ip}: {amps[ip]['typ']} - kein IPD, wird nicht gelesen")
            fehler = 1
            continue
        protokoll = []
        try:
            e = amp_lesen(
                ip, amps.get(ip, {}).get("hw_id", 0), not o.ohne_presetnamen, protokoll=protokoll
            )
        except OSError as f:
            print(f"{ip}: {f}")
            name = f"ipd_FEHLER_{ip.replace('.', '-')}_{datetime.datetime.now():%Y%m%d_%H%M%S}.json"
            with open(name, "w", encoding="utf-8") as g:
                json.dump(
                    {
                        "programm": f"ipd_lesen {VERSION}",
                        "ip": ip,
                        "ansage": amps.get(ip),
                        "fehler": str(f),
                        "versuche": protokoll,
                    },
                    g,
                    ensure_ascii=False,
                    indent=1,
                )
            print(f"  Fehlerprotokoll: {name}")
            fehler = 1
            continue
        name = f"ipd_{ip.replace('.', '-')}_{datetime.datetime.now():%Y%m%d_%H%M%S}.json"
        with open(name, "w", encoding="utf-8") as f:
            json.dump(e, f, ensure_ascii=False, indent=1)
        uebersicht(e)
        print(f"  gesichert: {name}")
    return fehler


if __name__ == "__main__":
    sys.exit(main())
