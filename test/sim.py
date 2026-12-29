# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Simulierte CVR und IPD fuer den Editor, mit Paketverlust, Ablehnungen und Presetplaetzen. Offsets hier unabhaengig von ampcontrol/formats."""

import random
import socket
import struct
import threading
import time

import cvr_lesen as C
import ipd_lesen as L


def nachr(fc, d, k=0):
    m = bytes([0x55, fc, 1, k, 0, 0, 0, 0, 0, 0]) + d
    l = len(m) + 3
    return m + struct.pack(">H", l) + bytes([(sum(m) + (l >> 8) + (l & 255)) & 255])


class Cvr(threading.Thread):
    A = {
        (9, 0): 369,
        (9, 1): 44,
        (10, 1): 48,
        (14, 0): 50,
        (14, 1): 54,
        (18, 1): 58,
        (0x25, 1): 59,
        (0x26, 1): 61,
        (0x27, 1): 62,
        (0x28, 1): 72,
        (0x29, 1): 74,
        (0x2A, 1): 76,
        (0x45, 1): 373,
        (0x4D, 1): 394,
        (0x24, 0): 225,
        (0x24, 1): 366,
    }

    def __init__(s, ip, port, pc, sync, verlust=0.03):
        super().__init__(daemon=True)
        s.d = bytearray(sync[:2687])
        s.pc = pc
        s.verstoss = []
        s.schreib = 0
        s.offen = 0
        s.r = random.Random(1)
        s.v = verlust
        s.pl = [None] * 40
        s.namen = ["leer"] * 40
        s.pl[4] = bytes(sync[:2687])
        s.namen[4] = "Alt5"
        s.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.s.bind((ip, port))
        s.start()

    def run(s):
        while True:
            b, (ip, _) = s.s.recvfrom(4096)
            if len(b) == 10:
                continue
            if b[4] < 1:
                s.verstoss.append("Anzahl 0")
            if s.r.random() < s.v:
                continue
            n = C.nachricht_pruefen(b[10:])
            fc, k, x, g, fl = n["fc"], n["kanal"], n["daten"], n["segment"], n["aus"]
            o = 36 + 515 * k
            if fc == 0x3B:
                if n["steuer"] == 1:
                    if x[0] == 1:
                        s.pl[x[1]] = bytes(s.d)
                        s.namen[x[1]] = x[2:34].split(b"\0")[0].decode()
                    elif x[0] == 2:
                        s.d = bytearray(s.pl[x[1]] or s.d)
                        nm = b"#%02d." % (x[1] + 1) + s.namen[x[1]].encode()
                        s.d[2160:2192] = nm.ljust(32, b"\0")
                    else:
                        s.verstoss.append("LOESCHEN")
                else:
                    s.antw(ip, fc, b"".join(q.encode().ljust(32, b"\0") for q in s.namen))
                continue
            if n["steuer"] == 1:
                s.schreib += 1
                if fc == 0x0F:
                    s.sb = x[0]
                    s.d[32] = x[0]
                    continue
                if fc == 0x11:
                    s.dl = x[0]
                    continue
                if fc == 0x3C:
                    s.gn = bytes(x)
                    continue
                if fc == 8:
                    p = 36 + 2060 + 120 + 4 * k
                elif fc == 0xC:
                    p = o + 24 + 5 * g
                elif fc in (0x1E, 0x1F, 0x20, 0x22):
                    p = (
                        o
                        + (85 if not fl else 226)
                        + 14 * g
                        + {0x1E: 0, 0x1F: 1, 0x20: 5, 0x22: 9}[fc]
                    )
                elif (fc, fl) in s.A:
                    p = o + s.A[(fc, fl)]
                else:
                    s.verstoss.append((fc, fl))
                    continue
                if (
                    fc == 0x27
                    and struct.unpack("<f", x)[0]
                    > struct.unpack_from("<f", s.d, o + 76)[0] / 2**0.5 + 0.1
                ):
                    continue  # RMS haengt am Peak
                s.d[p : p + len(x)] = x
                if not s.d[2160:].startswith(b"(M)"):
                    s.d[2160:2192] = (b"(M)" + s.d[2160:2192])[:32]
                continue
            if fc == 0x0F:
                d = bytes([getattr(s, "sb", 0)])
            elif fc == 6:
                import math as _m

                _z = time.time()
                _h = abs(_m.sin(_z * 5)) * (1 if _z % 60 < 40 else 0.3)
                d = (
                    struct.pack("<5f", 41, 40, 42, 41, 38)
                    + struct.pack(
                        "<4f",
                        *[
                            0 if getattr(s, "sb", 0) or not s.d[36 + 515 * q + 48] else x
                            for q, x in enumerate(
                                (8 + 14 * _h, 12 + 50 * _h, 9 + 13 * _h, 11 + 48 * _h)
                            )
                        ],
                    )
                    + bytes(16)
                    + bytes([0, 0, 1, 8])
                    + struct.pack("<4f", 0.6 + 0.9 * _h, 0.5 + 0.8 * _h, 0.1, 0)
                    + struct.pack("<4f", 0, max(0, _h * 4 - 3), 0, 0)
                    + bytes([1, 1, 1, 0])
                )
            elif fc == 0x11:
                d = bytes([getattr(s, "dl", 0)])
            elif fc == 0:
                d = (
                    b"V1.1.9-106119-DSP-3004".ljust(32, b"\0")
                    + getattr(s, "gn", b"Test".ljust(32, b"\0"))
                    + bytes(11)
                )
            elif fc == 0x1B:
                d = bytes(s.d)
            else:
                s.verstoss.append(fc)
                continue
            s.antw(ip, fc, d)

    def antw(s, ip, fc, d):
        m = nachr(fc, d)
        t = [m[i : i + 450] for i in range(0, len(m), 450)]
        for i, y in enumerate(t, 1):
            s.s.sendto(
                struct.pack("<HhBhBBB", 0xD903, 0x194, len(t), len(t[-1]), i, 0, 0) + y, (ip, s.pc)
            )


class Ipd:
    def __init__(s, ip, port, start, ablehn=0.1):
        s.verstoss = []
        s.ab = ablehn
        s.rechte = 0x0F
        s.sb = False
        s.schreib = 0
        s.speicher = 0
        s.taub = False
        s.verb = 0
        s.pl = {i: None for i in range(1, 101)}
        s.nm = {i: b"Empty".ljust(16) for i in s.pl}
        s.st = dict(start)
        s.leer = dict(start)
        s.nr = 6
        s.pl[6] = dict(start)
        s.nm[6] = b"CA1215_Top80".ljust(16)
        s.name = s.nm[6]
        s.srv = socket.create_server((ip, port))
        threading.Thread(target=s.ser, daemon=True).start()

    def ser(s):
        while True:
            c, _ = s.srv.accept()
            s.verb += 1
            threading.Thread(target=s.bed, args=(c,), daemon=True).start()

    def wert(s, a):
        if a == (13, 35, 0, 0):
            return struct.pack(">L", 1 | (4 if s.sb else 0))
        if a == (13, 30, 0, 0):
            return bytes((s.rechte,))
        if a == (13, 16, 0, 0):
            return getattr(s, "gn", b"IPD".ljust(16))
        if a == (9, 18, 0, 0):
            return struct.pack(">L", s.nr)
        if a[:2] == (9, 16):
            return s.name if a[2] == 0 else s.nm[a[2]]
        return s.st[a]

    def bed(s, c):
        hw = 7
        rnd = random.Random(3)
        T = L.MASKE
        puf = b""
        while True:
            try:
                q = c.recv(4096)
            except OSError:
                return
            if not q:
                return
            b = bytes(x ^ T[i % 32] for i, x in enumerate(q[4:-5]))
            a = tuple(b[2:6])
            cs = 170
            for x in q[:-1]:
                cs ^= x
            if q[:4] != b"\5DDJ" or cs != q[-1]:
                s.verstoss.append(q.hex())
                continue
            hw = hw % 255 + 1
            if rnd.random() < s.ab:
                c.sendall(b"DDN" + bytes(36) + bytes((q[-2], hw)) + b"Q")
                continue
            fr = []
            if b[0] == 3:
                fr = (
                    []
                    if s.taub and a == (5, 2, 128, 4) and s.verb % 2
                    else [(5, bytes(a) + s.wert(a))]
                )
            else:
                s.schreib += 1
                x = b[6:]
                if a == (9, 18, 0, 0):
                    s.nr = struct.unpack(">L", x)[0]
                elif a == (9, 16, 0, 0):
                    s.name = x
                elif a == (13, 16, 0, 0):
                    s.gn = x
                elif a == (11, 26, 0, 1):
                    if x == b"\1":
                        s.st = dict(s.pl[s.nr] or s.leer)
                        s.name = s.nm[s.nr] if s.pl[s.nr] else b"Factory Default".ljust(16)
                elif a == (11, 26, 0, 4):
                    s.sb = s.sb or x == b"\1"
                elif a == (11, 26, 0, 5):
                    s.sb = s.sb and x != b"\1"
                elif a == (11, 26, 0, 2):
                    if x == b"\1":
                        s.pl[s.nr] = dict(s.st)
                        s.nm[s.nr] = s.name
                        s.speicher += 1
                elif a in s.st:
                    if s.rechte & 2:
                        s.st[a] = x
                        if a[0] == 10 and x == b"\1":
                            for y in [
                                y for y in s.st if y[2] == a[2] and y[0] not in (1, 7, 8, 10, 14)
                            ]:
                                s.st[y[:2] + (a[2] + 1,) + y[3:]] = s.st[
                                    y
                                ]  # Koppeln kopiert A nach B
                        if (
                            s.st[(10, 25, 128, 2)] == b"\1"
                            and a[2] in (128, 129)
                            and a[0] not in (7, 8, 10, 14)
                        ):
                            s.st[a[:2] + (257 - a[2],) + a[3:]] = x  # gekoppelt
                else:
                    s.verstoss.append(a)
            import math as _m

            _z = time.time()
            _p = lambda f: int(8 + 9 * _m.sin(_z * f)) & 255
            d = b"".join(
                bytes((o, len(x) + 2)) + x
                for o, x in [
                    (1, bytes((_p(3), _p(2.6)))),
                    (2, bytes((_p(3), _p(2.6)))),
                    (8, b"\0\2"),
                ]
                + fr
            )
            k = 213
            for x in d:
                k ^= x
            d = (d + bytes((9, k))).ljust(36, b"\0")
            c.sendall(
                b"DDA" + bytes(x ^ T[i % 32] for i, x in enumerate(d)) + bytes((q[-2], hw)) + b"Q"
            )
