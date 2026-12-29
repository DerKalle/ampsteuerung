# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""CVR-Antworten in mehreren UDP-Teilen: ein verlorener Teil darf spaetere Antworten nicht festhalten."""

import os
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "programm"))
import cvr_lesen as C  # noqa: E402

gut = [0, 0]


def t(name, ok, info=""):
    gut[0 if ok else 1] += 1
    print("ok    " if ok else "FEHLER", name, "" if ok else info)


def teil(anzahl, nr, nutz):
    return struct.pack("<HhBhBBB", 0xD903, 0, anzahl, len(nutz), nr, 0, 0) + nutz


def rahmen(fc, daten):
    m = bytes([0x55, fc, 0, 0, 0, 0, 0, 0, 0, 0]) + daten
    m += struct.pack(">H", len(m) + 3)
    return m + bytes([sum(m) & 255])


v = C.Verbindung(port=0)
ziel = ("127.0.0.1", v.s.getsockname()[1])
amp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
amp.bind(("127.0.0.1", 0))


def senden(*teile):
    for x in teile:
        amp.sendto(x, ziel)
    return [m for _, m in v.empfangen(time.time() + 0.3)]


gross, klein = rahmen(0x1B, bytes(range(256)) * 8), rahmen(0x06, bytes(92))
d = [gross[:700], gross[700:1400], gross[1400:]]
t("mehrteilig", senden(teil(3, 1, d[0]), teil(3, 2, d[1]), teil(3, 3, d[2])) == [gross])
r = senden(teil(3, 1, d[0]), teil(3, 2, d[1]), teil(1, 1, klein), teil(1, 1, klein))
t("nach verlorenem Teil kommen die naechsten Antworten an", r == [klein, klein], len(r))
t("Puffer danach leer", not v.puffer, v.puffer)
t(
    "Teile doppelt",
    senden(teil(3, 1, d[0]), teil(3, 1, d[0]), teil(3, 2, d[1]), teil(3, 3, d[2])) == [gross],
)
t("Reihenfolge vertauscht", senden(teil(3, 2, d[1]), teil(3, 1, d[0]), teil(3, 3, d[2])) == [gross])
anders = d[1][:-1] + b"x"
r = senden(
    teil(3, 1, d[0]), teil(3, 2, anders), teil(3, 1, d[0]), teil(3, 2, d[1]), teil(3, 3, d[2])
)
t("neue Nachricht nach verlorenem letzten Teil", r == [gross], len(r))
senden(teil(3, 1, d[0]))
time.sleep(1.1)
t("alte Teile verfallen", senden(teil(3, 2, d[1]), teil(3, 3, d[2]), teil(1, 1, klein)) == [klein])
print("GESAMT", gut)
sys.exit(1 if gut[1] else 0)
