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
"""cvr_lesen.py 0.5 - liest CVR DSP-3004 (und baugleiche) im Netz aus. NUR LESEN.

  python3 cvr_lesen.py suchen              Amps im Netz finden (Firmware, Name, MAC)
  python3 cvr_lesen.py lesen alle          alles lesen, je Amp eine JSON-Datei
  python3 cvr_lesen.py lesen 192.168.1.50  nur dieser Amp
  python3 cvr_lesen.py vergleich a.json b.json

Grundlage: offizielle Doku "118 UDP Communication protocol" des Herstellers.
Gesendet werden ausschliesslich Abfragen (Steuercode 02) aus einer festen Liste
von Funktionen; der Paketbauer verweigert alles andere. Dazu die Quittung
(10-Byte-Kopf), die das Protokoll fuer jedes empfangene Paket verlangt.
Laeuft ohne Zusatzpakete (Python 3.8+). Fuer die Einstellungen der Kanaele
nutzt es cvrpreset.py, wenn es im selben Ordner liegt.
"""

import argparse
import json
import os
import socket
import struct
import sys
import time

VERSION = "0.5"
AMP_PORT = 45455  # Amp empfaengt hier
PC_PORT = 45454  # Amp antwortet hierhin
ABFRAGE = 0x02

# Nur diese Funktionen werden je gesendet, und nur als Abfrage.
ERLAUBT = {
    0x00: "Grunddaten (Firmware, Name, MAC, max. Gain)",
    0x06: "Temperatur, Spannung, Strom, Zustand",
    0x0B: "Signalquelle",
    0x0F: "Ein/Standby",
    0x11: "Display-Sperre",
    0x1B: "alle Einstellungen (Synchrondaten)",
}
ZUSTAND = {
    0: "normal",
    1: "Standby",
    2: "Fehler",
    3: "offen",
    4: "Ueberlast",
    5: "Clip",
    6: "DC-Schutz",
    7: "Netzteilfehler",
    8: "-",
}
QUELLE = {0: "analog", 1: "Dante", 2: "AES3", 3: "Auto/Backup"}


# ---------- Pakete ----------


def anfrage(fc, kanal=0, aus=0):
    """Abfragepaket. Verweigert alles, was keine Abfrage aus der Liste ist."""
    if fc not in ERLAUBT:
        raise ValueError("Funktion %#x ist nicht freigegeben" % fc)
    instr = bytes([0x55, fc, ABFRAGE, kanal, 0, 0, 0, 0, 0, aus])
    assert instr[2] == ABFRAGE
    laenge = len(instr) + 3
    pruef = (sum(instr) + (laenge >> 8) + (laenge & 0xFF)) & 0xFF
    nutz = instr + struct.pack(">H", laenge) + bytes([pruef])
    kopf = struct.pack("<HhBhBBB", 0xD903, 0, 1, len(nutz), 1, 0, 0)
    return kopf + nutz


def kopf_lesen(b):
    flag, modell, anzahl, letzte, nr, zustand, _ = struct.unpack("<HhBhBBB", b[:10])
    return {
        "flag": flag,
        "modell": modell,
        "anzahl": anzahl,
        "letzte": letzte,
        "nr": nr,
        "zustand": zustand,
    }


def quittung(b):
    k = bytearray(b[:10])
    k[8] = 1
    return bytes(k)


def nachricht_pruefen(m):
    if len(m) < 13 or m[0] != 0x55:
        raise ValueError("kein gueltiger Rahmen")
    laenge = struct.unpack(">H", m[-3:-1])[0]
    if (sum(m[:-1]) & 0xFF) != m[-1]:
        raise ValueError("Pruefsumme falsch")
    if laenge != len(m):
        raise ValueError("Laenge %d statt %d" % (len(m), laenge))
    return {
        "fc": m[1],
        "steuer": m[2],
        "kanal": m[3],
        "segment": m[4],
        "aus": m[9],
        "daten": m[10:-3],
    }


class Verbindung:
    def __init__(self, port=PC_PORT, timeout=1.5, amp_port=AMP_PORT):
        self.amp_port = amp_port
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Windows laesst mit SO_REUSEADDR zwei Programme auf denselben Port: dort exklusiv oeffnen
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            self.s.bind(("", port))
        except OSError as e:
            raise SystemExit(
                "Port %d belegt (laeuft die CVR-Software?). Bitte schliessen. %s" % (port, e)
            )
        self.s.settimeout(timeout)
        self.puffer = {}

    def senden(self, ip, paket):
        try:
            self.s.sendto(paket, (ip, self.amp_port))
        except OSError as e:
            raise SystemExit(
                "Laptop hat gerade keine Verbindung zu %s (%s). Kabel, WLAN und eigene Adresse pruefen (ip a)."
                % (ip, e.strerror)
            )

    def empfangen(self, bis):
        """Liefert (ip, nachricht) fuer jede vollstaendige Nachricht bis zum Zeitpunkt bis."""
        while time.time() < bis:
            self.s.settimeout(max(0.05, bis - time.time()))
            try:
                b, (ip, port) = self.s.recvfrom(4096)
            except socket.timeout:
                return
            if len(b) < 10:
                continue
            k = kopf_lesen(b)
            if k["flag"] != 0xD903:
                continue
            if k["zustand"] == 1 or len(b) == 10:  # Quittung des Amps auf unsere Anfrage
                continue
            self.s.sendto(quittung(b), (ip, port))
            teil, jetzt, p = b[10:], time.time(), self.puffer.get(ip)
            if (
                p
                and p["anzahl"] == k["anzahl"]
                and p["teile"].get(k["nr"]) == teil
                and k["nr"] == max(p["teile"])
            ):
                continue  # Wiederholung, weil unsere Quittung verloren ging
            # Geht im WLAN ein Teil verloren, darf der Rest nicht liegen bleiben: sonst passt keine
            # spaetere Antwort dieses Amps mehr dazu und er bleibt bis zum Neustart stumm
            if (
                not p
                or p["anzahl"] != k["anzahl"]
                or k["nr"] in p["teile"]
                or jetzt - p["zeit"] > 1.0
            ):
                p = self.puffer[ip] = {"anzahl": k["anzahl"], "teile": {}}
            p["teile"][k["nr"]], p["zeit"] = teil, jetzt
            if all(i in p["teile"] for i in range(1, k["anzahl"] + 1)):
                m = b"".join(p["teile"][i] for i in range(1, k["anzahl"] + 1))
                del self.puffer[ip]
                yield ip, m

    def frage(self, ip, fc, kanal=0, aus=0, warten=2.0, versuche=3):
        for _ in range(versuche):
            self.senden(ip, anfrage(fc, kanal, aus))
            for qip, m in self.empfangen(time.time() + warten):
                if qip != ip:
                    continue
                try:
                    n = nachricht_pruefen(m)
                except ValueError:
                    continue
                if n["fc"] == fc and (fc in (0x00, 0x06, 0x0F, 0x11, 0x1B) or n["kanal"] == kanal):
                    return n
        return None


# ---------- Auswerten ----------


def text(b):
    b = b.split(b"\0")[0]
    for enc in ("gb2312", "latin-1"):
        try:
            return b.decode(enc).strip()
        except UnicodeDecodeError:
            pass
    return ""


def grunddaten(d):
    if len(d) < 71:
        return {"roh": d.hex()}
    return {
        "firmware": text(d[0:32]),
        "name": text(d[32:64]),
        "mac": ":".join("%02X" % x for x in d[64:70]),
        "max_gain_db": d[70],
    }


def messwerte(d):
    if len(d) < 92:
        return {"roh": d.hex()}
    f = lambda o, n, st=2: [round(x, st) for x in struct.unpack_from("<%df" % n, d, o)]
    return {
        "temperatur_c": f(0, 4),
        "netzteil_c": f(16, 1)[0],
        "ausgang_v": f(20, 4),
        "ausgang_a": f(36, 4, 4),
        "zustand": [ZUSTAND.get(x, x) for x in d[52:56]],
        "eingang_v": f(56, 4, 4),
        "begrenzung_db": f(72, 4),
        "eingang_clip": ["Clip" if x == 0 else "ok" for x in d[88:92]],
    }


def geraeteteil(d):
    """Felder ausserhalb der vier Kanalbloecke (Firmware 1.1.9, 2687 Byte): Kopf und Anhang."""
    if len(d) != 2687:
        return None
    o = 36 + 4 * 515 + 64 + 32  # Kopf, Kanaele, Verknuepfungen, Presetname
    return {
        "standby": d[32],
        "display_gesperrt": d[33],
        "bruecke_ab": d[34] == 0,
        "bruecke_cd": d[35] == 0,
        "eingang_stumm_roh": list(d[o : o + 4]),
        "gain_db": [round(x, 1) for x in struct.unpack_from("<4f", d, o + 24)],
        "noise_gate_schwelle": list(struct.unpack_from("<4b", d, o + 40)),
    }


def einstellungen(d):
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "presets"))
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import cvrpreset as C
    except ImportError:
        return {"hinweis": "cvrpreset.py fehlt, nur Rohdaten", "laenge": len(d)}
    try:
        e = C.sd_lesen(d)
        g = geraeteteil(d)
        for i, k in enumerate(e["kanaele"]):  # klare Namen wie in der CVR-Software
            k["trim_db"], k["volume_db"] = k["gain_out"], k["gain_in"]
            k["quellen"] = [q + 1 for q, m in enumerate(k["matrix"]) if m[1]]
            if g:
                k["gain_db"], k["noise_gate"] = (
                    g["gain_db"][i],
                    {"ein": k["noise"] == 0, "schwelle": g["noise_gate_schwelle"][i]},
                )
        return {"laenge": len(d), "kanaele": e["kanaele"], "szene": e.get("szene"), "geraet": g}
    except Exception as ex:  # noqa: BLE001
        return {"hinweis": "Aufbau unbekannt (%s), nur Rohdaten" % ex, "laenge": len(d)}


def suchziele():
    """Rundruf an alle eigenen Netze. Windows schickt 255.255.255.255 nur ueber einen Anschluss, z. B. nur ins WLAN."""
    z = ["255.255.255.255", "169.254.255.255"]
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127."):
                z.append(ip.rsplit(".", 1)[0] + ".255")
    except OSError:
        pass
    return tuple(dict.fromkeys(z))


def eigene():
    try:
        return [
            ip
            for ip in socket.gethostbyname_ex(socket.gethostname())[2]
            if not ip.startswith(("127.", "169.254."))
        ]
    except OSError:
        return []


def einzeln_suchen(v, netze=None):
    """Wenn der Rundruf nichts findet: alle 254 Adressen je Netz einzeln fragen, rund 2 s je Netz."""
    da = {}
    for netz in dict.fromkeys(netze or [ip.rsplit(".", 1)[0] for ip in eigene()]):
        ab = getattr(v, "nr", None)
        for i in range(1, 255):
            try:
                v.senden("%s.%d" % (netz, i), anfrage(0x00))
            except (OSError, SystemExit):
                pass
            time.sleep(0.002)
        if ab is not None:
            v.lokal.ab = ab  # auch Antworten zaehlen, die waehrend des Fragens kamen
        for ip, m in v.empfangen(time.time() + 1.2):
            try:
                n = nachricht_pruefen(m)
            except ValueError:
                continue
            if n["fc"] == 0x00:
                da[ip] = grunddaten(n["daten"])
    return da


def suchen(v, dauer=2.0, ziele=None):
    gefunden, letzter, ging = {}, None, False
    for _ in range(3):  # UDP kann verloren gehen: dreimal fragen
        for z in ziele or suchziele():
            try:
                v.senden(z, anfrage(0x00))
                ging = True
            except SystemExit as f:  # ein Anschluss ohne Netz darf die anderen nicht aufhalten
                letzter = f
        if not ging:
            raise letzter
        for ip, m in v.empfangen(time.time() + dauer / 3):
            try:
                n = nachricht_pruefen(m)
            except ValueError:
                continue
            if n["fc"] == 0x00:
                gefunden[ip] = grunddaten(n["daten"])
    return gefunden


def amp_lesen(v, ip):
    erg = {
        "ip": ip,
        "zeit": time.strftime("%Y-%m-%d %H:%M:%S"),
        "werkzeug": "cvr_lesen " + VERSION,
        "fehlt": [],
    }
    n = v.frage(ip, 0x00)
    erg["grunddaten"] = grunddaten(n["daten"]) if n else None
    n = v.frage(ip, 0x06)
    erg["messwerte"] = messwerte(n["daten"]) if n else None
    for fc, name, umw in (
        (0x0F, "standby", lambda x: "Standby" if x else "ein"),
        (0x11, "display_gesperrt", lambda x: bool(x)),
        (0x0B, "quelle", lambda x: QUELLE.get(x, x)),
    ):
        n = v.frage(ip, fc)
        if n and n["daten"]:
            erg[name] = umw(n["daten"][0])
        else:
            erg["fehlt"].append(name)
    n = v.frage(ip, 0x1B, warten=4.0)
    if n:
        erg["einstellungen"] = einstellungen(n["daten"])
        erg["synchrondaten_hex"] = n["daten"].hex()
    else:
        erg["fehlt"].append("einstellungen")
    return erg


def uebersicht(e):
    g = e.get("grunddaten") or {}
    z = [
        "%s  %s  Firmware %s  MAC %s"
        % (e["ip"], g.get("name", "?"), g.get("firmware", "?"), g.get("mac", "?"))
    ]
    if "display_gesperrt" in e:
        z.append(
            "  Display gesperrt: %s, %s, Quelle %s"
            % (
                "ja" if e["display_gesperrt"] else "nein",
                e.get("standby", "?"),
                e.get("quelle", "?"),
            )
        )
    k = (e.get("einstellungen") or {}).get("kanaele")
    if k:
        z.append("  Preset im Amp: %s" % (e["einstellungen"].get("szene") or "-"))
        for i, c in enumerate(k):
            z.append(
                "  Kanal %d: %-16s In %-4s Volume %+.1f  Trim %+.1f  Gain %s dB  Delay %.2f ms  RMS %.1f V  Peak %.1f V%s"
                % (
                    i + 1,
                    c.get("name") or "-",
                    "+".join(map(str, c.get("quellen", []))) or "-",
                    c["gain_in"],
                    c["gain_out"],
                    c.get("gain_db", "?"),
                    c["delay_out"],
                    c["rms"]["schwelle"],
                    c["peak"]["schwelle"],
                    "  invertiert" if c["invert"] else "",
                )
            )
    if e.get("fehlt"):
        z.append("  ohne Antwort: " + ", ".join(e["fehlt"]))
    return "\n".join(z)


def vergleich(a, b):
    ka, kb = (
        (a.get("einstellungen") or {}).get("kanaele") or [],
        (b.get("einstellungen") or {}).get("kanaele") or [],
    )
    unt = []

    def tief(x, y, pfad):
        if isinstance(x, dict) and isinstance(y, dict):
            for k in sorted(set(x) | set(y)):
                tief(x.get(k), y.get(k), pfad + "." + k)
        elif isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
            for i, (p, q) in enumerate(zip(x, y)):
                tief(p, q, "%s[%d]" % (pfad, i))
        elif x != y:
            unt.append((pfad.lstrip("."), x, y))

    tief(ka, kb, "kanal")
    return unt


def main():
    ap = argparse.ArgumentParser(description="CVR-Amps nur lesen")
    u = ap.add_subparsers(dest="befehl", required=True)
    s = u.add_parser("suchen")
    s.add_argument("--an", default="255.255.255.255", help="Broadcast- oder Einzeladresse")
    s = u.add_parser("lesen")
    s.add_argument("ziel", help="IP oder 'alle'")
    s.add_argument("--an", default="255.255.255.255")
    s = u.add_parser("vergleich")
    s.add_argument("a")
    s.add_argument("b")
    for p in u.choices.values():
        p.add_argument("--amp-port", type=int, default=AMP_PORT, help=argparse.SUPPRESS)
        p.add_argument("--pc-port", type=int, default=PC_PORT, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.befehl == "vergleich":
        x, y = json.load(open(a.a)), json.load(open(a.b))
        d = vergleich(x, y)
        print("keine Unterschiede" if not d else "\n".join("%s: %s -> %s" % t for t in d))
        return
    v = Verbindung(a.pc_port, amp_port=a.amp_port)
    if a.befehl == "suchen":
        g = suchen(v, ziele=(a.an,))
        if not g:
            print("Keine CVR gefunden. Gleiches Netz? Firewall (UDP %d/%d)?" % (AMP_PORT, PC_PORT))
        for ip, x in sorted(g.items()):
            print(
                "%-15s  %-24s Firmware %-22s MAC %s"
                % (ip, x.get("name", "?"), x.get("firmware", "?"), x.get("mac", "?"))
            )
        return
    ziele = sorted(suchen(v, ziele=(a.an,))) if a.ziel == "alle" else [a.ziel]
    if not ziele:
        print("Keine CVR gefunden.")
        return
    for ip in ziele:
        e = amp_lesen(v, ip)
        name = "cvr_%s_%s.json" % (ip.replace(".", "-"), time.strftime("%Y%m%d_%H%M%S"))
        json.dump(e, open(name, "w"), ensure_ascii=False, indent=1)
        print(uebersicht(e))
        print("  gespeichert: " + name)


if __name__ == "__main__":
    main()
