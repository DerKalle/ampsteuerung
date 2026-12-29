# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
import os
import sys
import time

T = os.path.dirname(os.path.abspath(__file__))
Q = os.environ.get("AMP_PROGRAMM") or next(
    x for x in (T + "/../programm", T + "/..") if os.path.exists(x + "/ampsteuerung.py")
)
sys.path.insert(0, Q)
import formate as F
import sim

P = [int(x) for x in sys.argv[1].split(",")]


def muster():  # neutrales Testpreset: Tops je aus einem Eingang, Subs aus beiden summiert
    d = F.cvr_lesen(open(Q + "/vorlage.sd", "rb").read(), "Test Top Sub")
    for i, k in enumerate(d["kanaele"]):
        sub = i % 2
        k["name"] = ("B18 Test " if sub else "Top Test ") + "LR"[i // 2]
        k["ein"]["aus"] = True
        k[("hp", "lp")[sub]] = {"an": True, "typ": "LR24", "hz": 80.0}
        for j, m in enumerate(k["mix"]):
            m.update(an=j < 2 and (bool(sub) or j == i // 2), db=0.0)
    x = F.cvr_schreiben(d)
    return x[0] if isinstance(x, tuple) else x


a = open(os.environ["AMP_PRESET"], "rb").read() if os.environ.get("AMP_PRESET") else muster()
i = F.ipd_roh(F.ic_lesen(open(Q + "/vorlage.icpreset", "rb").read()))
S = [sim.Cvr("127.0.0.1", P[2], P[1], a), sim.Cvr("127.0.0.2", P[2], P[1], a)]
I = [sim.Ipd("127.0.0.3", P[0], i), sim.Ipd("127.0.0.4", P[0], i)]
S[0].gn = b"CVR Rack links".ljust(32, b"\0")
S[1].gn = b"CVR Rack rechts".ljust(32, b"\0")
I[0].gn = b"IPD Delay".ljust(16)
I[1].gn = b"IPD Monitore".ljust(16)
print("sim", flush=True)
while 1:
    time.sleep(2)
    print([x.verstoss for x in S + I], flush=True)
