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
"""Leser für CVR-DSP-Dateien (.sl Einzelbox, .eq8 EQ). Nur lesen."""

import struct

PEQ_TYP = [
    "Peak",
    "LowShelf",
    "HighShelf",
    "Allpass1",
    "Allpass2",
    "GenLow",
    "GenHigh",
    "BWLowShelf",
    "BWHighShelf",
    "BesLowShelf",
    "BesHighShelf",
]
XO_TYP = ["BW12", "Bes12", "LR12", "BW18", "BW24", "Bes24", "LR24", "BW36", "BW48", "Bes48", "LR48"]


def _s(b):
    return b.split(b"\0")[0].decode("cp1252", "replace").strip()


class R:
    def __init__(s, b, o=0):
        s.b, s.o = b, o

    def f(s, fmt):
        v = struct.unpack_from("<" + fmt, s.b, s.o)
        s.o += struct.calcsize("<" + fmt)
        return v if len(v) > 1 else v[0]

    def raw(s, n):
        v = s.b[s.o : s.o + n]
        s.o += n
        return v


def filter10(r):
    baender = []
    for i in range(10):
        typ, gain, freq, q, reset = r.f("bfffB")
        baender.append(
            dict(typ=typ, gain=round(gain, 2), freq=round(freq, 1), q=round(q, 3), aus=reset)
        )
    bypass = r.f("B")
    return baender, bypass


def kanal(r):
    k = {}
    k["geraet"] = _s(r.raw(32))
    k["fir_name"] = _s(r.raw(32))
    fir = r.f("512f")
    k["fir_aktiv"] = any(abs(x) > 1e-9 for x in fir[1:]) or abs(fir[0] - 1) > 1e-9
    k["fir_bypass"] = r.f("B")
    k["filter"], k["eq_bypass"] = filter10(r)
    k["gain"], k["delay_ms"] = [round(x, 3) for x in r.f("ff")]
    k["invert"] = r.f("B")
    a, rel, thr, byp, auto, mx = r.f("hBfBBf")
    k["rms"] = dict(
        attack=a, release=rel, schwelle=round(thr, 2), bypass=byp, auto=auto, max=round(mx, 2)
    )
    h, d, thr, byp, mx = r.f("hhfBf")
    k["peak"] = dict(hold=h, decay=d, schwelle=round(thr, 2), bypass=byp, max=round(mx, 2))
    k["mute"] = r.f("B")
    k["last"] = round(r.f("f"), 2)
    k["name"] = _s(r.raw(16))
    deq = r.raw(105)
    k["deq_bypass"] = deq[-1]
    return k


def sl_lesen(b):
    r = R(b)
    kopf = dict(
        marke=_s(r.raw(40)),
        familie=_s(r.raw(40)),
        modell=_s(r.raw(40)),
        wege=_s(r.raw(50)),
        notiz=_s(r.raw(80)),
        td=r.f("i"),
    )
    rest = len(b) - 254
    if rest % 2415:
        raise ValueError("unbekannte Länge %d" % len(b))
    kopf["kanaele"] = [kanal(r) for _ in range(rest // 2415)]
    return kopf


def eq8_lesen(b):
    if len(b) != 141:
        raise ValueError("Länge %d" % len(b))
    bd, byp = filter10(R(b))
    return dict(filter=bd, bypass=byp)


def _block4(r):
    k = {}
    k["abgleich"] = [r.f("ff") for _ in range(3)]
    k["matrix"] = [r.f("fB") for _ in range(4)]
    k["gain_out"], k["mute_out"], k["quelle"], k["delay_in"], k["delay_out"], k["invert"] = r.f(
        "fBBffB"
    )
    a, rel, thr, byp, auto, mx = r.f("hBfBBf")
    k["rms"] = dict(
        attack=a, release=rel, schwelle=round(thr, 2), bypass=byp, auto=auto, max=round(mx, 2)
    )
    h, d, thr, byp, mx = r.f("hhfBf")
    k["peak"] = dict(hold=h, decay=d, schwelle=round(thr, 2), bypass=byp, max=round(mx, 2))
    k["filter_in"], k["in_bypass"] = filter10(r)
    k["filter"], k["eq_bypass"] = filter10(r)
    k["dzdy"], k["fir_bypass"], k["gain_in"], k["noise"], k["last"] = r.f("BBfBf")
    k["quellname"] = _s(r.raw(16))
    k["name"] = _s(r.raw(16))
    deq = r.raw(105)
    k["deq_bypass"] = deq[-1]
    for x in ("gain_out", "delay_in", "delay_out", "gain_in", "last"):
        k[x] = round(k[x], 3)
    return k


def sd_lesen(b, basis=36):
    d = dict(geraet=_s(b[:32]))
    r = R(b, basis)
    d["kanaele"] = [_block4(r) for _ in range(4)]
    r.f("8i")
    r.f("8i")
    d["szene"] = _s(r.raw(32).lstrip(b"\x00"[:0]))
    i = b.rfind(b"FIR==")
    d["fir_fuss"] = _s(b[i:]) if i > 0 else None
    return d
