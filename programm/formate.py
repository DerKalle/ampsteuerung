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
"""formate.py 0.2 - Presets von CVR und IPD lesen, aendern und schreiben (nur Dateien und Bytes, kein Netz).

Ein Preset ist ein Dokument: {"amp": "CVR"|"IPD", "name", "kanaele": [...], "basis": base64}.
"basis" sind die Originaldaten. Geschrieben werden nur Felder, die sich gegenueber der Basis geaendert haben, alles andere
bleibt Byte fuer Byte wie im Original. Eine Tabelle je Amp beschreibt jedes Feld einmal: fuer Datei UND Netz.
"""

import base64
import io
import json
import math
import pickletools
import re
import struct
import time
import zipfile

import cvrpreset as P
import icpreset as I
import ipd_lesen as L

VERSION = "0.2"
CVR_XO = P.XO_TYP
IPD_XO = {
    0: "BW6",
    16: "Bes6",
    1: "BW12",
    17: "Bes12",
    33: "LR12",
    2: "BW18",
    18: "Bes18",
    3: "BW24",
    19: "Bes24",
    35: "LR24",
}
CVR_EQ = [
    "Glocke",
    "Low Shelf",
    "High Shelf",
    "Allpass 1",
    "Allpass",
    "GenLow",
    "GenHigh",
    "BWLowShelf",
    "BWHighShelf",
    "BesLowShelf",
    "BesHighShelf",
]
IPD_EQ = {
    128: "Glocke",
    129: "Notch",
    130: "Allpass",
    131: "Low Shelf",
    132: "High Shelf",
    133: "Bandpass",
    134: "Hochpass",
    136: "Tiefpass",
}
GESAMT = 2687  # Synchrondaten der CVR; dahinter in der Datei: FIR
KANAL, BASIS, ANHANG = 515, 36, 36 + 4 * 515
SZENE = ANHANG + 64
AMPGAIN = ANHANG + 120
IPD_FEST = 32.6  # feste Verstaerkung IPD, gemessen


class Fehler(ValueError):
    pass


def rund(x, n=3):
    return round(float(x), n)


# ---------- CVR ----------
# Feld -> (Offset im Kanalblock, Format, Funktion, Segment, Ein-/Ausgang)   Offsets < 0: Anhang
def _cvr_felder():
    f = {
        "trim": (44, "<f", 0x09, 0, 1),
        "mute": (48, "B", 0x0A, 0, 1),
        "delay_ein": (50, "<f", 0x0E, 0, 0),
        "delay": (54, "<f", 0x0E, 0, 1),
        "invert": (58, "B", 0x12, 0, 1),
        "peak_hold": (72, "<h", 0x28, 0, 1),
        "peak_decay": (74, "<h", 0x29, 0, 1),
        "peak_v": (76, "<f", 0x2A, 0, 1),
        "rms_attack": (59, "<h", 0x25, 0, 1),
        "rms_release": (61, "B", 0x26, 0, 1),
        "rms_v": (62, "<f", 0x27, 0, 1),
        "volume": (369, "<f", 0x09, 0, 0),
        "gate": (373, "B", 0x45, 0, 1),
        "name": (394, "16s", 0x4D, 0, 1),
        "gain": (-1, "<f", 0x08, 0, 0),
    }
    for q in range(4):
        f["mix%d" % q] = (24 + 5 * q, "<fB", 0x0C, q, 1)
    for s, start, flag in (("e", 85, 0), ("a", 226, 1)):
        for b in range(10):
            o = start + 14 * b
            f["%s%d_typ" % (s, b)] = (o, "b", 0x1E, b, flag)
            f["%s%d_hz" % (s, b)] = (o + 5, "<f", 0x20, b, flag)
            if 0 < b < 9:
                f["%s%d_db" % (s, b)] = (o + 1, "<f", 0x1F, b, flag)
                f["%s%d_q" % (s, b)] = (o + 9, "<f", 0x22, b, flag)
        f["%s_aus" % s] = (start + 140, "B", 0x24, 0, flag)
    return f


CVR = _cvr_felder()
# Felder ohne bekannten Schreibbefehl: nur vergleichen und melden
CVR_FEST = {
    "Signalquelle": (49, "B"),
    "RMS-Limiter umgehen": (66, "B"),
    "RMS automatisch": (67, "B"),
    "Peak-Limiter umgehen": (80, "B"),
    "FIR umgehen": (368, "B"),
}


def cvr_ort(feld, k):
    o, fmt = CVR[feld][:2]
    return (AMPGAIN + 4 * k if o < 0 else BASIS + KANAL * k + o), fmt


def cvr_roh(b, feld, k):
    o, fmt = cvr_ort(feld, k)
    w = struct.unpack_from(fmt, b, o)
    return w if len(w) > 1 else w[0]


def _band(typ, hz, db, q, namen):
    an = typ >= 0
    t = typ if an else -typ - 1
    return {
        "an": an,
        "typ": namen[t] if t < len(namen) else str(t),
        "hz": rund(hz, 2),
        "db": rund(db, 2),
        "q": rund(q),
    }


def cvr_lesen(b, name=None):
    """Synchrondaten oder .sd -> Dokument."""
    if len(b) < GESAMT or not b[:32].split(b"\0")[0]:
        raise Fehler("Keine CVR-Daten (Länge %d)" % len(b))
    ks = []
    for k in range(4):
        w = lambda f: cvr_roh(b, f, k)
        seite = {}
        for s in "ea":
            seite[s] = {
                "aus": bool(w(s + "_aus")),
                "hp": {
                    x: y
                    for x, y in _band(w(s + "0_typ"), w(s + "0_hz"), 0, 0, CVR_XO).items()
                    if x in ("an", "typ", "hz")
                },
                "lp": {
                    x: y
                    for x, y in _band(w(s + "9_typ"), w(s + "9_hz"), 0, 0, CVR_XO).items()
                    if x in ("an", "typ", "hz")
                },
                "eq": [
                    _band(*(w("%s%d_%s" % (s, n, x)) for x in ("typ", "hz", "db", "q")), CVR_EQ)
                    for n in range(1, 9)
                ],
            }
        ks.append(
            {
                "name": w("name").split(b"\0")[0].decode("cp1252", "replace").strip(),
                "gain": rund(w("gain"), 2),
                "trim": rund(w("trim"), 2),
                "volume": rund(w("volume"), 2),
                "offen": bool(w("mute")),
                "delay": rund(w("delay")),
                "invert": bool(w("invert")),
                "mix": [
                    {"an": bool(w("mix%d" % q)[1]), "db": rund(w("mix%d" % q)[0], 2)}
                    for q in range(4)
                ],
                **seite["a"],
                "ein": {**seite["e"], "delay": rund(w("delay_ein"))},
                "gate": not w("gate"),
                "schutz": {
                    "peak_v": rund(w("peak_v"), 2),
                    "peak_hold": w("peak_hold"),
                    "peak_decay": w("peak_decay"),
                    "rms_v": rund(w("rms_v"), 2),
                    "rms_attack": w("rms_attack"),
                    "rms_release": w("rms_release"),
                },
            }
        )
    szene = b[SZENE : SZENE + 32].split(b"\0")[0].decode("cp1252", "replace").strip()
    return {
        "amp": "CVR",
        "name": name or re.sub(r"^\(M\)|#\d\d\.", "", szene) or "CVR",
        "kanaele": ks,
        "basis": base64.b64encode(bytes(b)).decode(),
    }


def _typ_code(x, namen):
    if x["typ"] not in namen:
        raise Fehler("Filtertyp %s gibt es auf der CVR nicht" % x["typ"])
    t = namen.index(x["typ"])
    return t if x["an"] else -t - 1


def grenze(was, x, lo, hi):
    try:
        x = float(x)
    except (TypeError, ValueError):
        raise Fehler("%s: keine Zahl" % was)
    if not math.isfinite(x) or not lo - 1e-9 <= x <= hi + 1e-9:
        raise Fehler("%s: %g liegt außerhalb von %g bis %g" % (was, x, lo, hi))
    return x


def cvr_werte(k, nr=0, streng=True):
    """Kanal des Dokuments -> {feld: Rohwert}, mit Grenzen des Amps (am Geraet ermittelt)."""
    n = "Kanal %d" % (nr + 1)
    g = lambda was, x, lo, hi: grenze("%s %s" % (n, was), x, lo, hi)
    s = k["schutz"]
    w = {
        "trim": g("Trim", k["trim"], -80, 18),
        "volume": g("Volume", k["volume"], -80, 18),
        "gain": g("Gain", k["gain"], 25, 49),
        "mute": int(bool(k["offen"])),
        "delay": g("Delay", k["delay"], 0, 20),
        "delay_ein": g("Eingangs-Delay", k["ein"]["delay"], 0, 20),
        "invert": int(bool(k["invert"])),
        "gate": int(not k["gate"]),
        "peak_v": g("Peak-Limiter", s["peak_v"], 1, 204.2),
        "peak_hold": int(g("Peak-Hold", s["peak_hold"], 1, 2000)),
        "peak_decay": int(g("Peak-Decay", s["peak_decay"], 2, 1000)),
        "rms_v": g("RMS-Limiter", s["rms_v"], 1, 144.6),
        "rms_attack": int(g("RMS-Attack", s["rms_attack"], 1, 10000)),
        "rms_release": int(g("RMS-Release", s["rms_release"], 2, 64)),
        "name": k["name"].encode("cp1252", "replace")[:15].ljust(16, b"\0"),
    }
    if streng and s["rms_v"] * math.sqrt(2) > s["peak_v"] * 1.02:
        raise Fehler("%s: RMS-Limiter liegt über dem Peak-Limiter" % n)
    for q, m in enumerate(k["mix"]):
        w["mix%d" % q] = (g("Mixer", m["db"], -80, 18), int(bool(m["an"])))
    for p, t in (("a", k), ("e", k["ein"])):
        w[p + "_aus"] = int(bool(t["aus"]))
        for b, x in ((0, t["hp"]), (9, t["lp"])):
            w["%s%d_typ" % (p, b)], w["%s%d_hz" % (p, b)] = (
                _typ_code(x, CVR_XO),
                g("Weiche", x["hz"], 10, 24000),
            )
        if len(t["eq"]) != 8:
            raise Fehler("%s: die CVR hat 8 EQ-Bänder" % n)
        for b, x in enumerate(t["eq"], 1):
            r = "%s%d_" % (p, b)
            w[r + "typ"], w[r + "hz"] = _typ_code(x, CVR_EQ), g("EQ Frequenz", x["hz"], 10, 24000)
            w[r + "db"], w[r + "q"] = g("EQ Pegel", x["db"], -40, 18), g("EQ Q", x["q"], 0, 30)
    return w


def gleich(fmt, a, b):
    if fmt == "<fB":
        return a[1] == b[1] and abs(a[0] - b[0]) < 0.011
    if fmt == "<f":
        return abs(a - b) <= max(0.0051, 1e-5 * abs(b))
    if fmt == "16s":
        return a.split(b"\0")[0].strip() == b.split(b"\0")[0].strip()
    return a == b


def cvr_schreiben(d, voll=False):
    """Dokument -> Bytes (.sd). Nur geaenderte Felder werden ersetzt."""
    b = bytearray(base64.b64decode(d["basis"]))
    for k, x in enumerate(d["kanaele"]):
        for f, w in cvr_werte(x, k).items():
            o, fmt = cvr_ort(f, k)
            if not gleich(fmt, cvr_roh(b, f, k), w):
                struct.pack_into(fmt, b, o, *(w if isinstance(w, tuple) else (w,)))
    kern = (
        bytes(b[:SZENE])
        + ("(M)" + d["name"]).encode("cp1252", "replace")[:31].ljust(32, b"\0")
        + bytes(b[SZENE + 32 : GESAMT])
    )
    fir = bytes(b[GESAMT:])
    if not fir:  # aus dem Amp gelesen: neutraler FIR-Anhang aus der Vorlage
        fir = open(__file__.replace("formate.py", "vorlage.sd"), "rb").read()[GESAMT:]
    return kern + fir


# ---------- CVR-Einzelbox (.sl) und EQ (.eq8) ----------
SL_KOPF, SL_KANAL = 254, 2415


def _sl_ort():
    o = 32 + 32 + 2048 + 1
    f = {
        "a": o,
        "trim": o + 141,
        "delay": o + 145,
        "invert": o + 149,
        "rms": o + 150,
        "peak": o + 163,
        "mute": o + 176,
        "name": o + 181,
    }
    return f


SL = _sl_ort()


def filter_lesen(b, o):
    r = [struct.unpack_from("<bfff", b, o + 14 * n) for n in range(10)]
    band = lambda x, namen: _band(x[0], x[2], x[1], x[3], namen)
    kurz = lambda x: {y: x[y] for y in ("an", "typ", "hz")}
    return {
        "hp": kurz(band(r[0], CVR_XO)),
        "lp": kurz(band(r[9], CVR_XO)),
        "eq": [band(x, CVR_EQ) for x in r[1:9]],
        "aus": bool(b[o + 140]),
    }


def filter_packen(t):
    eq = (
        [(_typ_code(t["hp"], CVR_XO), 0, t["hp"]["hz"], 0)]
        + [(_typ_code(x, CVR_EQ), x["db"], x["hz"], x["q"]) for x in t["eq"]]
        + [(_typ_code(t["lp"], CVR_XO), 0, t["lp"]["hz"], 0)]
    )
    if len(eq) != 10:
        raise Fehler("Die CVR hat 8 EQ-Bänder")
    return b"".join(struct.pack("<bfffB", *x, 0) for x in eq) + bytes([int(bool(t["aus"]))])


def neutral(amp="CVR"):
    if amp == "IPD":
        k = {
            "name": "",
            "gain": 0.0,
            "offen": True,
            "delay": 0.0,
            "invert": False,
            "aus": False,
            "mix": [{"an": False, "db": 0.0} for _ in range(4)],
            "hp": {"an": False, "typ": "BW24", "hz": 20.0},
            "lp": {"an": False, "typ": "BW24", "hz": 20000.0},
            "eq": [_leer() for _ in range(10)],
        }
        return k
    k = cvr_lesen(open(__file__.replace("formate.py", "vorlage.sd"), "rb").read())["kanaele"][0]
    k.update(
        name="",
        gain=33.0,
        trim=0.0,
        volume=0.0,
        offen=True,
        delay=0.0,
        invert=False,
        gate=False,
        hp={"an": False, "typ": "LR24", "hz": 20.0},
        lp={"an": False, "typ": "LR24", "hz": 19900.0},
        eq=[_leer() for _ in range(8)],
        aus=False,
        mix=[{"an": q == 0, "db": 0.0} for q in range(4)],
    )
    k["ein"].update(
        eq=[_leer() for _ in range(8)],
        hp={"an": False, "typ": "LR24", "hz": 20.0},
        lp={"an": False, "typ": "LR24", "hz": 19900.0},
        delay=0.0,
    )
    k["schutz"] = {
        "peak_v": 100.0,
        "peak_hold": 20,
        "peak_decay": 320,
        "rms_v": 28.0,
        "rms_attack": 1500,
        "rms_release": 3,
    }
    return k


def _leer():
    return {"an": False, "typ": "Glocke", "hz": 1000.0, "db": 0.0, "q": 1.0}


def sl_lesen(b):
    """Einzelbox -> Liste von Kanaelen (ohne Eingang: Mixer, Volume und Gain fehlen in der Datei)."""
    if len(b) <= SL_KOPF or (len(b) - SL_KOPF) % SL_KANAL:
        raise Fehler("Keine .sl-Datei (Länge %d)" % len(b))
    aus = []
    for n in range((len(b) - SL_KOPF) // SL_KANAL):
        o = SL_KOPF + n * SL_KANAL
        at, re_, th = struct.unpack_from("<hBf", b, o + SL["rms"])
        ho, de, pk = struct.unpack_from("<hhf", b, o + SL["peak"])
        tr, dl = struct.unpack_from("<ff", b, o + SL["trim"])
        aus.append(
            {
                "name": P._s(b[o + SL["name"] : o + SL["name"] + 16]),
                "trim": rund(tr, 2),
                "delay": rund(dl),
                "invert": bool(b[o + SL["invert"]]),
                **filter_lesen(b, o + SL["a"]),
                "schutz": {
                    "peak_v": rund(pk, 2),
                    "peak_hold": ho,
                    "peak_decay": de,
                    "rms_v": rund(th, 2),
                    "rms_attack": at,
                    "rms_release": re_,
                },
            }
        )
    return aus


def sl_schreiben(k):
    b = bytearray(open(__file__.replace("formate.py", "vorlage.sl"), "rb").read())
    cvr_werte(
        {
            **neutral(),
            **{
                x: k[x]
                for x in ("name", "trim", "delay", "invert", "hp", "lp", "eq", "aus", "schutz")
            },
        }
    )  # Grenzen pruefen
    o, s = SL_KOPF, k["schutz"]
    b[o + SL["a"] : o + SL["a"] + 141] = filter_packen(k)
    struct.pack_into("<ffB", b, o + SL["trim"], k["trim"], k["delay"], int(bool(k["invert"])))
    struct.pack_into(
        "<hBf", b, o + SL["rms"], int(s["rms_attack"]), int(s["rms_release"]), s["rms_v"]
    )
    struct.pack_into(
        "<hhf", b, o + SL["peak"], int(s["peak_hold"]), int(s["peak_decay"]), s["peak_v"]
    )
    b[o + SL["mute"]] = 1
    n = k["name"].encode("cp1252", "replace")[:15].ljust(16, b"\0")
    b[o + SL["name"] : o + SL["name"] + 16] = n
    b[120:170] = (
        k["name"].encode("cp1252", "replace")[:15].ljust(50, b"\0")
    )  # Name des Wegs im Kopf
    return bytes(b)


# ---------- IPD ----------
IPD_ALLE = L.parameterliste(False)
IPD_ADR = {a for n, a in IPD_ALLE.items() if not n.startswith(("Geraet/", "Preset/"))}
IPD_KOPPLUNG = ((10, 25, 0, 2), (10, 25, 128, 2))
IPD_GRENZEN = {
    (0, 0): (-48, 12),
    (2, 8): (0, 2000),
    (4, 1): (19, 20001),
    (3, 1): (19, 20001),
    (6, 4): (-60, 36.82),
    (6, 6): (10, 100),
    (12, 4): (-60, 39.78),
    (12, 27): (1.2, 25.1),
    (12, 5): (0, 10000),
    (12, 6): (0, 10000),
    (12, 7): (0, 10000),
    (5, 0): (-12, 12),
    (5, 1): (20, 20000),
    (5, 2): (0.1, 25),
    (1, 0): (-48, 12),
    (12, 0): (-48, 24),
}


def ipd_packen(a, x):
    fmt, t = L.FORMATE[a[1]]
    if fmt == "16s":
        return str(x).encode("latin1", "replace")[:16].ljust(16)
    if a[:2] in IPD_GRENZEN:
        lo, hi = IPD_GRENZEN[a[:2]]
        if (
            a[2] < 2 and a[:2] in ((6, 4), (12, 4))
        ):  # Eingangs-Limiter: Grenzen am Geraet gemessen (REVIEW); alte Dateien stehen teils darueber
            hi = 24 if a[0] == 6 else 37.82
            x = max(-48, min(hi, float(x)))
        x = grenze("IPD %s" % next((n for n, y in IPD_ALLE.items() if y == a), a), x, lo, hi)
    return struct.pack(fmt, int(round(float(x) * t)))


def ipd_zahl(a, r):
    fmt, t = L.FORMATE[a[1]]
    v = struct.unpack(fmt, r)[0]
    return v.split(b"\0")[0].decode("latin1").strip() if fmt == "16s" else v / t


def _ipd_seite(w, c):
    g = lambda a, m, n=0: w[(a, m, c, n)]
    xo = lambda s: {
        "an": bool(g(s, 24)),
        "typ": IPD_XO.get(int(g(s, 3)), str(int(g(s, 3)))),
        "hz": rund(g(s, 1), 1),
    }
    return {
        "name": g(14, 16).strip() if isinstance(g(14, 16), str) else "",
        "gain": rund(g(0, 0), 2),
        "offen": not g(7, 14),
        "delay": rund(g(2, 8)),
        "invert": bool(g(8, 15)),
        "aus": False,
        "hp": xo(4),
        "lp": xo(3),
        "eq": [
            {
                "an": bool(g(5, 24, n)),
                "typ": IPD_EQ.get(int(g(5, 3, n)), str(int(g(5, 3, n)))),
                "hz": rund(g(5, 1, n), 1),
                "db": rund(g(5, 0, n), 2),
                "q": rund(g(5, 2, n), 2),
            }
            for n in range(10)
        ],
        "schutz": {
            "limit_dbv": rund(g(6, 4), 2),
            "limit_release": rund(g(6, 6), 0),
            "komp_dbv": rund(g(12, 4), 2),
            "komp_ratio": rund(g(12, 27), 1),
            "komp_attack": rund(g(12, 5), 0),
            "komp_hold": rund(g(12, 7), 0),
            "komp_release": rund(g(12, 6), 0),
            "komp_gain": rund(g(12, 0), 2),
        },
    }


def ipd_dokument(w, name, basis):
    """w: {(block, feld, kanal, nr): Zahl/Text}"""
    w = dict(w)
    for c in (0, 1):  # aeltere Dateien kennen den Eingangs-Limiter nicht: Vorgabe des Amps
        for a, x in (((6, 4, c, 0), 24.0), ((6, 6, c, 0), 50.0)):
            if w.get(a) is None:
                w[a] = x
    fehlt = [a for a in IPD_ADR if w.get(a) is None]
    if fehlt:
        raise Fehler("Im IPD-Preset fehlen %d Werte" % len(fehlt))
    ks = []
    for i in (0, 1):
        k = _ipd_seite(w, 128 + i)
        k["ein"] = _ipd_seite(w, i)
        k["mix"] = [
            {"an": bool(w[(1, 24, i, q)]), "db": rund(w[(1, 0, i, q)], 2)} for q in range(4)
        ]
        ks.append(k)
    return {
        "amp": "IPD",
        "name": name,
        "kanaele": ks,
        "kopplung": [bool(w[a]) for a in IPD_KOPPLUNG],
        "basis": basis,
    }


def ipd_werte(d):
    """Dokument -> {adresse: Zahl/Text} fuer alle schreibbaren Adressen."""
    w = {}
    if len(d["kanaele"]) != 2:
        raise Fehler("Der IPD hat 2 Kanäle")
    code = {v: k for k, v in IPD_XO.items()}
    eqc = {v: k for k, v in IPD_EQ.items()}
    for i, k in enumerate(d["kanaele"]):
        for c, x in ((128 + i, k), (i, k["ein"])):
            for s, y in ((4, x["hp"]), (3, x["lp"])):
                if y["typ"] not in code:
                    raise Fehler("Weiche %s gibt es auf dem IPD nicht" % y["typ"])
                w[(s, 1, c, 0)], w[(s, 3, c, 0)], w[(s, 24, c, 0)] = (
                    y["hz"],
                    code[y["typ"]],
                    int(y["an"]),
                )
            if len(x["eq"]) != 10:
                raise Fehler("Der IPD hat 10 EQ-Bänder")
            for n, y in enumerate(x["eq"]):
                if y["typ"] not in eqc:
                    raise Fehler("Filtertyp %s gibt es auf dem IPD nicht" % y["typ"])
                (
                    w[(5, 0, c, n)],
                    w[(5, 1, c, n)],
                    w[(5, 2, c, n)],
                    w[(5, 3, c, n)],
                    w[(5, 24, c, n)],
                ) = y["db"], y["hz"], y["q"], eqc[y["typ"]], int(y["an"])
            s = x["schutz"]
            w.update(
                {
                    (0, 0, c, 0): x["gain"],
                    (7, 14, c, 0): int(not x["offen"]),
                    (2, 8, c, 0): x["delay"],
                    (8, 15, c, 0): int(x["invert"]),
                    (14, 16, c, 0): x["name"],
                    (6, 4, c, 0): s["limit_dbv"],
                    (6, 6, c, 0): s["limit_release"],
                    (12, 4, c, 0): s["komp_dbv"],
                    (12, 27, c, 0): s["komp_ratio"],
                    (12, 5, c, 0): s["komp_attack"],
                    (12, 7, c, 0): s["komp_hold"],
                    (12, 6, c, 0): s["komp_release"],
                    (12, 0, c, 0): s["komp_gain"],
                }
            )
        for q, m in enumerate(k["mix"]):
            w[(1, 0, i, q)], w[(1, 24, i, q)] = m["db"], int(m["an"])
    for a, x in zip(IPD_KOPPLUNG, d["kopplung"]):
        w[a] = int(x)
    return w


def ipd_ungleich(d, seite):
    """Welche gekoppelten Werte in A und B verschieden sind (seite 0 Eingaenge, 1 Ausgaenge).
    Name, Mixer, Mute und Polaritaet koppelt der IPD nicht (REVIEW am Geraet, 24.12.2026)."""
    r, a = ipd_roh(d), 128 * seite
    return [
        x
        for x in r
        if x[2] == a and x[0] not in (1, 7, 8, 10, 14) and r[x] != r[(x[0], x[1], a + 1, x[3])]
    ]


def ipd_entkoppeln(d):
    """Der Link kopiert nur Einstellungen von A nach B und koppelt im Betrieb nichts (gemessen 24.12.2026).
    Das Programm schreibt gleiche Kanaele selbst, im Amp bleibt der Link deshalb immer aus."""
    return {**d, "kopplung": [False, False]}, []


def ipd_roh(d):
    """Dokument -> {adresse: Bytes}, so wie der Amp sie liefert."""
    return {a: ipd_packen(a, x) for a, x in ipd_werte(d).items()}


def ic_lesen(b, name=None):
    try:
        w = {tuple(k): v for k, v in I.lesen(b).items()}
    except Exception:  # beschaedigte Datei: zipfile, pickle und base64 werfen Verschiedenes
        raise Fehler("Keine lesbare .icpreset-Datei")
    n = str(w.get((9, 16, 0, 0)) or "").strip()
    return ipd_dokument(w, name or n or "IPD", base64.b64encode(b).decode())


def ic_schreiben(d):
    b = (
        base64.b64decode(d["basis"])
        if d.get("basis")
        else open(__file__.replace("formate.py", "vorlage.icpreset"), "rb").read()
    )
    alt = {tuple(k): v for k, v in I.lesen(b).items()}
    neu = {}
    for a, x in ipd_werte(d).items():
        if a not in alt and a[0] == 6 and a[2] < 2:  # in aelteren Dateien nicht vorhanden
            continue
        if ipd_packen_frei(a, x) != ipd_packen_frei(a, alt[a]):
            ipd_packen(a, x)  # Grenzen pruefen
            neu[a] = x
    if str(alt.get((9, 16, 0, 0)) or "").strip() != d["name"][:16]:
        neu[(9, 16, 0, 0)] = d["name"][:16]
    return ic_bauen(b, neu, re.sub(r"[^\w .+-]", "_", d["name"])[:40] or "Preset")


def ipd_packen_frei(a, x):
    fmt, t = L.FORMATE[a[1]]
    return (
        str(x).encode("latin1", "replace")[:16].ljust(16)
        if fmt == "16s"
        else struct.pack(fmt, int(round(float(x) * t)))
    )


def ic_bauen(vorlage, werte, name):
    """Setzt Werte in einer vorhandenen .icpreset und prueft durch Wiedereinlesen, dass sich sonst nichts aendert."""
    y = zipfile.ZipFile(io.BytesIO(vorlage))
    (info,) = y.infolist()
    roh = base64.b64decode(I._entschluesseln(y.read(info)))
    alt, ops, st, ints = I.lesen(vorlage), list(pickletools.genops(roh)), [], []
    for n, (op, a, p) in enumerate(ops):
        if op.name == "MARK":
            ints = []
        elif op.name == "INT" and len(ints) < 4:
            ints.append(a)
        elif op.name in ("FLOAT", "INT", "STRING", "UNICODE", "NONE") and len(ints) == 4:
            st.append(
                (tuple(ints), op.name, p, ops[n + 1][2])
            )  # einzelne Dateien fuehren ein Feld doppelt: alle ersetzen
            ints = []
    for k, art, a, b in sorted(st, key=lambda x: -x[2]):
        if k not in werte:
            continue
        if art in ("STRING", "UNICODE"):
            t = str(werte[k]).encode("ascii", "replace").decode()[:16].ljust(16).replace("\\", "_")
            neu = (b"S" + repr(t).encode() if art == "STRING" else b"V" + t.encode()) + b"\n"
        elif art == "FLOAT":
            neu = b"F" + repr(float(werte[k])).encode() + b"\n"
        else:
            raise Fehler("Feld %s lässt sich in dieser Datei nicht ändern" % (k,))
        roh = roh[:a] + neu + roh[b:]
    k64 = base64.b64encode(roh)
    zu = base64.urlsafe_b64encode(
        bytes((k64[i] + I.KEY[i % len(I.KEY)]) % 256 for i in range(len(k64)))
    )
    aus = io.BytesIO()
    z = zipfile.ZipFile(aus, "w", info.compress_type)
    i2 = zipfile.ZipInfo(name + ".icpreset")
    i2.compress_type, i2.create_system, i2.external_attr = (
        info.compress_type,
        info.create_system,
        info.external_attr,
    )
    z.writestr(i2, zu)
    z.close()
    neu = I.lesen(aus.getvalue())
    for k, v in alt.items():
        s = werte.get(tuple(k), v)
        if tuple(k) in werte and isinstance(v, str):
            s = str(s).encode("ascii", "replace").decode()[:16].ljust(16)
        if neu[k] != s:
            raise Fehler("Selbstprüfung der .icpreset fehlgeschlagen (%s)" % (tuple(k),))
    return aus.getvalue()


# ---------- eigene Datei (beide Amps, auch Teile) ----------
EIGEN = "tmf-preset/1"
AMPDATEI = "tmf-amp/1"
TEILE = {
    "kanal": None,
    "eq": ("eq",),
    "weichen": ("hp", "lp"),
    "limiter": ("schutz",),
    "eingang": ("ein",),
}


def eigen_schreiben(d):
    return json.dumps({"format": EIGEN, **d}, ensure_ascii=False, indent=1).encode()


def eigen_lesen(b):
    d = json.loads(b.decode("utf-8"))
    if d.get("format") != EIGEN:
        raise Fehler("Unbekannte .json-Datei")
    del d["format"]
    if "teil" in d:
        if (
            d["teil"] not in TEILE
            or d.get("amp") not in ("CVR", "IPD")
            or not isinstance(d.get("daten"), dict)
        ):
            raise Fehler("Teil-Datei unvollständig")
        return d
    (cvr_schreiben if d.get("amp") == "CVR" else ipd_roh)(d)  # wirft bei unvollstaendigen Daten
    return d


# ---------- Box: ein Preset fuer eine Box, mit einer Fassung je Amp ----------
BOX = "tmf-box/2"
BOXFELDER = ("name", "gain", "trim", "delay", "invert", "aus", "hp", "lp", "eq", "schutz")


def box_pruefen(amp, k):
    if amp == "CVR":
        cvr_werte({**neutral(), **{x: k[x] for x in BOXFELDER if x in k}})
    else:
        d = ic_lesen(open(__file__.replace("formate.py", "vorlage.icpreset"), "rb").read())
        d["kanaele"][0].update({x: k[x] for x in BOXFELDER if x in k})
        ipd_roh(d)


def box_bauen(name, amp, k, alt=None, messung=None, notiz=None, stand=None, von_hand=False):
    """Legt eine Box an oder ergaenzt eine vorhandene um die Fassung fuer diesen Amp."""
    k = {x: k[x] for x in BOXFELDER if x in k}
    box_pruefen(amp, k)
    d = alt or {"format": BOX, "name": name, "messung": None, "notiz": "", "fassungen": {}}
    d["fassungen"][amp] = {**k, "stand": stand or time.strftime("%Y-%m-%d")}
    if amp == "IPD" and von_hand:
        d["fassungen"][amp]["von_hand"] = (
            True  # wird bei Aenderungen an der CVR-Fassung nicht neu berechnet
        )
    d["messung"] = messung or d.get("messung")
    d["notiz"] = notiz if notiz is not None else d.get("notiz", "")
    return d


def box_lesen(d, fuer=None):
    """Fassung fuer den gewuenschten Amp, sonst die vorhandene (der Aufrufer rechnet dann um)."""
    f = d.get("fassungen") or {}
    amp = fuer if fuer in f else next((a for a in ("CVR", "IPD") if a in f), None)
    if not amp:
        raise Fehler("Die Box-Datei enthält keine Fassung")
    k = {x: y for x, y in f[amp].items() if x not in ("stand", "von_hand")}
    box_pruefen(amp, k)
    return {
        "teil": "kanal",
        "amp": amp,
        "name": d.get("name", ""),
        "daten": k,
        "messung": d.get("messung"),
        "notiz": d.get("notiz", ""),
        "fassungen": {a: x.get("stand", "") for a, x in f.items()},
    }


# ---------- Messung: Box ohne Preset, komplexer Gang ----------
MESSUNG = "tmf-messung/1"
LATENZ = {"CVR": 1.778, "IPD": 0.537, "": 0.0}  # ms, am Geraet gemessen
RASTER = [10 * 2 ** (i / 48) for i in range(0, 527)]


def rew_text(t):
    """REW: File > Export > Export measurement as text. Spalten Frequenz, dB, Phase."""
    z = []
    for r in t.replace("\r", "\n").split("\n"):
        r = r.strip()
        if not r or not (r[0].isdigit() or r[0] == "."):
            continue
        w = re.split(r"[;\t ]+", r) if re.search(r"[;\t ]", r) else r.split(",")
        w = [x for x in (y.strip(", ") for y in w) if x]
        try:
            w = [float(x.replace(",", ".")) for x in w[:3]]
        except ValueError:
            continue
        if len(w) == 3 and w[0] > 0:
            z.append(w)
    if len(z) < 20:
        raise Fehler(
            "Keine REW-Messung mit Phase gefunden. In REW: File, Export, Export measurement as text, mit Phase."
        )
    z.sort()
    return z


def rastern(z, ms=0.0):
    """Auf 1/48 Oktave, Phase abgewickelt interpoliert. ms: Laufzeit, die herausgerechnet wird."""
    f, ph, aus, alt, dreh = [x[0] for x in z], [], [], None, 0.0
    for x in z:
        p = x[2] + 360 * x[0] * ms / 1000
        if alt is not None:
            p += dreh
            while p - alt > 180:
                p -= 360
                dreh -= 360
            while p - alt < -180:
                p += 360
                dreh += 360
        ph.append(p)
        alt = p
    i = 0
    for q in RASTER:
        if q < f[0] or q > f[-1]:
            continue
        while f[i + 1] < q:
            i += 1
        a = (q - f[i]) / ((f[i + 1] - f[i]) or 1)
        aus.append(
            [
                round(q, 3),
                round(z[i][1] + a * (z[i + 1][1] - z[i][1]), 3),
                round((ph[i] + a * (ph[i + 1] - ph[i]) + 180) % 360 - 180, 2),
            ]
        )
    return aus


def messung_bauen(box, teile, amp="", abstand_cm=0.0, notiz="", zeitreferenz=False):
    """teile: [{"text", "durchmesser", "anzahl"}]. Mehrere Teile (Membran, Oeffnungen) werden im Nahfeld nach Durchmesser gewichtet summiert."""
    if amp not in LATENZ:
        raise Fehler("Amp der Messung unbekannt")
    ms = LATENZ[amp] + grenze("Abstand", abstand_cm, -500, 5000) / 34.3
    k = [
        (
            rastern(rew_text(t["text"]), ms),
            grenze("Durchmesser", t.get("durchmesser") or 1, 0.1, 500),
            int(grenze("Anzahl", t.get("anzahl") or 1, 1, 50)),
        )
        for t in teile
    ]
    n = set.intersection(*({x[0] for x in r} for r, _, _ in k))
    p, bez = [], k[0][1] * k[0][2] if len(k) > 1 else 1
    for q in sorted(n):
        s = 0
        for r, d, z in k:
            x = next(y for y in r if y[0] == q) if len(k) > 1 else None
            if x:
                s += (
                    10 ** (x[1] / 20)
                    * complex(math.cos(math.radians(x[2])), math.sin(math.radians(x[2])))
                    * d
                    * z
                    / bez
                )
        if len(k) > 1:
            p.append(
                [
                    q,
                    round(20 * math.log10(abs(s) + 1e-12), 3),
                    round(math.degrees(math.atan2(s.imag, s.real)), 2),
                ]
            )
    p = p or k[0][0]
    if len(p) < 48:
        raise Fehler("Die Messung deckt weniger als eine Oktave ab")
    return {
        "format": MESSUNG,
        "box": box,
        "zeit": time.strftime("%Y-%m-%d %H:%M"),
        "amp": amp,
        "abstand_cm": abstand_cm,
        "teile": len(k),
        "notiz": notiz,
        "zeitreferenz": bool(zeitreferenz),
        "punkte": p,
    }


def laden(name, b, fuer=None):
    """Beliebige Datei -> {"preset": dok} oder {"teil", "amp", "daten"}."""
    e = name.lower().rsplit(".", 1)[-1]
    stamm = re.sub(r"\.[^.]+$", "", name.replace("\\", "/").split("/")[-1])
    if e == "sd":
        return {"preset": cvr_lesen(b, stamm)}
    if e == "icpreset":
        return {"preset": ic_lesen(b, stamm)}
    if e == "sl":
        ks = sl_lesen(b)
        return {"teil": "kanal", "amp": "CVR", "name": stamm, "daten": ks[0], "weitere": ks[1:]}
    if e == "eq8":
        if len(b) != 141:
            raise Fehler("Keine .eq8-Datei")
        return {"teil": "eq8", "amp": "CVR", "name": stamm, "daten": filter_lesen(b, 0)}
    if e == "json":
        j = json.loads(b.decode("utf-8"))
        if j.get("format") == BOX:
            return box_lesen(j, fuer)
        if j.get("format") in (MESSUNG, AMPDATEI):
            return {"art": j["format"].split("/")[0][4:], "inhalt": j}
        d = eigen_lesen(b)
        return (
            {"teil": d["teil"], "amp": d["amp"], "name": d.get("name", stamm), "daten": d["daten"]}
            if "teil" in d
            else {"preset": d}
        )
    raise Fehler("Dateityp .%s kenne ich nicht (geht: .sd, .sl, .eq8, .icpreset, .json)" % e)


def speichern(d, art, kanal=0):
    """Dokument -> (Bytes, Endung)."""
    if art == "json":
        eigen_lesen(eigen_schreiben(d))
        return eigen_schreiben(d), "json"
    if art == "sd" and d["amp"] == "CVR":
        b = cvr_schreiben(d)
        n = cvr_lesen(b)
        for k, (x, y) in enumerate(zip(d["kanaele"], n["kanaele"])):
            u = [
                f for f, w in cvr_werte(x, k).items() if not gleich(CVR[f][1], cvr_roh(b, f, k), w)
            ]
            if u:
                raise Fehler("Selbstprüfung: Kanal %d, %s" % (k + 1, ", ".join(u[:4])))
        return b, "sd"
    if art == "sl" and d["amp"] == "CVR":
        b = sl_schreiben(d["kanaele"][kanal])
        return b, "sl"
    if art == "eq8" and d["amp"] == "CVR":
        return filter_packen(d["kanaele"][kanal]), "eq8"
    if art == "icpreset" and d["amp"] == "IPD":
        return ic_schreiben(d), "icpreset"
    raise Fehler("Dieses Format passt nicht zu einem %s-Preset (vorher umrechnen)" % d["amp"])


# ---------- CVR <-> IPD ----------
def shelf_ipd(s):
    return round(min(25.0, max(8.4, 6 + 9.6 * s)), 1)


def shelf_cvr(w):
    return round(max(0.25, (min(25.0, max(3.0, w)) - 6) * 5 / 48), 3)


def _glocke_db(f, hz, db, q, fs):
    w, w0 = 2 * math.pi * f / fs, 2 * math.pi * hz / fs
    A, a = 10 ** (db / 40), math.sin(w0) / 2 / q
    z = complex(math.cos(w), math.sin(w))
    h = lambda x: abs((1 + x) - 2 * math.cos(w0) / z + (1 - x) / z / z)
    return 20 * math.log10(h(a * A) / h(a / A))


def teilen(b):
    """Glocke ueber 12 dB -> zwei gleiche Glocken mit angepasster Guete; (baender, groesster Fehler dB)."""
    fs = [b["hz"] * 2 ** (i / 6) for i in range(-18, 19) if 15 < b["hz"] * 2 ** (i / 6) < 20000]
    ziel = [_glocke_db(f, b["hz"], b["db"], b["q"], 48000) for f in fs]
    best = min(
        (
            max(
                abs(2 * _glocke_db(f, b["hz"], b["db"] / 2, b["q"] * r / 50, 96000) - z)
                for f, z in zip(fs, ziel)
            ),
            b["q"] * r / 50,
        )
        for r in range(20, 101)
    )
    return [
        {**b, "db": round(b["db"] / 2, 2), "q": round(min(25, max(0.1, best[1])), 1)}
        for _ in (0, 1)
    ], best[0]


def _leer_eq(n):
    return [_leer() for _ in range(n)]


def eq_wandeln(eq, von, nach):
    if von == nach:
        return eq, []
    h, aus = [], []
    aktiv = [
        b
        for b in eq
        if b["an"] and (abs(b["db"]) > 0.01 or b["typ"] in ("Allpass", "Allpass 1", "Notch"))
    ]
    for b in aktiv:
        c = dict(b)
        if "Shelf" in b["typ"]:
            if b["typ"] not in ("Low Shelf", "High Shelf"):
                h.append("%s bei %g Hz geht nicht, weggelassen" % (b["typ"], b["hz"]))
                continue
            c["q"] = shelf_ipd(b["q"]) if nach == "IPD" else shelf_cvr(b["q"])
            if nach == "IPD" and abs(c["db"]) > 12:
                c["db"] = math.copysign(12, c["db"])
                h.append("%s %g Hz: der IPD kann nur 12 dB" % (b["typ"], b["hz"]))
        elif b["typ"] == "Allpass":
            c["q"] = round(b["q"] * 2 if nach == "IPD" else b["q"] / 2, 2)
        elif b["typ"] != "Glocke":
            h.append(
                "%s bei %g Hz gibt es dort nicht, weggelassen (Phase ändert sich)"
                % (b["typ"], b["hz"])
            )
            continue
        elif nach == "IPD" and abs(b["db"]) > 24:
            c["db"], c["q"] = math.copysign(24, b["db"]), b["q"]
            h.append(
                "%g Hz: %.1f dB gehen auf dem IPD nicht, auf 24 dB begrenzt" % (b["hz"], b["db"])
            )
            aus += teilen(c)[0]
            continue
        elif nach == "IPD" and abs(b["db"]) > 12:
            t, f = teilen(b)
            aus += t
            h.append(
                "%g Hz: %.1f dB auf zwei Bänder geteilt (Abweichung höchstens %.1f dB)"
                % (b["hz"], b["db"], f)
            )
            continue
        if nach == "IPD":
            c["q"] = round(min(25, max(0.1, c["q"])), 1)
        aus.append(c)
    n = 10 if nach == "IPD" else 8
    if len(aus) > n:
        weg = sorted(
            (b for b in aus if b["typ"] in ("Glocke", "Low Shelf", "High Shelf")),
            key=lambda b: abs(b["db"]),
        )[: len(aus) - n]
        h.append(
            "Zu viele Bänder: weggelassen wurde "
            + ", ".join("%g Hz %+.1f dB" % (b["hz"], b["db"]) for b in weg)
        )
        aus = [b for b in aus if not any(b is x for x in weg)]
    return aus + _leer_eq(n - len(aus)), h


def weiche_wandeln(x, von, nach, was):
    namen = CVR_XO if nach == "CVR" else list(IPD_XO.values())
    c, h = dict(x), []
    if von != nach and x["typ"] == "Bes24" and x["an"]:
        h.append("%s Bessel 24 klingt auf CVR und IPD nicht gleich" % was)
    if x["typ"] not in namen:
        steil = lambda t: int(re.sub(r"\D", "", t))
        c["typ"] = min(
            namen, key=lambda t: (abs(steil(t) - steil(x["typ"])), t[:2] != x["typ"][:2])
        )
        if x["an"]:
            h.append("%s %s gibt es dort nicht, ersetzt durch %s" % (was, x["typ"], c["typ"]))
    if not x["an"]:
        c["hz"] = (
            (20.0 if was == "Hochpass" else 19900.0)
            if nach == "CVR"
            else (20.0 if was == "Hochpass" else 20000.0)
        )
    return c, h


def schutz_wandeln(s, von, nach, hp):
    if von == nach:
        return dict(s), []
    h, f = [], hp["hz"] if hp["an"] else 30.0
    if nach == "IPD":
        pk = 20 * math.log10(s["peak_v"] / math.sqrt(2))
        if pk > 36.82:
            h.append("Peak %.0f V: der IPD kann höchstens 98 V" % s["peak_v"])
        a = min(3000, round(100000 / f))
        return {
            "limit_dbv": round(min(36.82, pk), 2),
            "limit_release": float(min(100, max(10, round(16000 / s["peak_decay"])))),
            "komp_dbv": round(min(39.78, 20 * math.log10(s["rms_v"])), 2),
            "komp_ratio": 25.0,
            "komp_attack": float(a),
            "komp_hold": float(round(a / 2)),
            "komp_release": float(round(a * 2.5)),
            "komp_gain": 0.0,
        }, h
    return {
        "peak_v": round(10 ** (s["limit_dbv"] / 20) * math.sqrt(2), 1),
        "peak_hold": max(1, round(1000 / f)),
        "peak_decay": min(1000, max(20, round(16000 / max(10, s["limit_release"])))),
        "rms_v": round(min(10 ** (s["komp_dbv"] / 20), 10 ** (s["limit_dbv"] / 20)), 1),
        "rms_attack": int(min(2000, max(1, s["komp_attack"]))),
        "rms_release": 3,
    }, h


def kanal_wandeln(k, von, nach):
    """Kanal fuer den anderen Amp umrechnen. Liefert (Kanal ohne Eingang, Hinweise)."""
    eq, h = eq_wandeln(k["eq"], von, nach)
    hp, h1 = weiche_wandeln(k["hp"], von, nach, "Hochpass")
    lp, h2 = weiche_wandeln(k["lp"], von, nach, "Tiefpass")
    s, h3 = schutz_wandeln(k["schutz"], von, nach, k["hp"])
    o = {
        "name": k["name"],
        "delay": k["delay"],
        "invert": k["invert"],
        "aus": k["aus"],
        "hp": hp,
        "lp": lp,
        "eq": eq,
        "schutz": s,
    }
    if k["aus"] and nach == "IPD":
        h3.append("Der EQ war umgangen; der IPD kennt das nicht, die Bänder sind jetzt aus")
        o["aus"] = False
        for b in o["eq"]:
            b["an"] = False
    if nach == "IPD" and "gain" in k and "trim" in k:
        g = k["gain"] + k["trim"] + k.get("volume", 0) - IPD_FEST
        o["gain"] = round(min(12, max(-48, g)), 1)
        if abs(g - o["gain"]) > 0.05:
            h3.append("Gain %+.1f dB geht auf dem IPD nicht" % g)
    elif nach == "CVR" and "gain" in k:
        o["gain"], o["trim"] = 33.0, round(min(18, IPD_FEST + k["gain"] - 33), 1)
    if nach == "CVR" and k["delay"] > 20:
        h3.append("Delay %.1f ms: die CVR kann höchstens 20 ms" % k["delay"])
        o["delay"] = 20.0
    return o, h + h1 + h2 + h3
