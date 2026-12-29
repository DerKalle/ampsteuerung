# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

T = os.path.dirname(os.path.abspath(__file__))
Q = os.environ.get("AMP_PROGRAMM") or next(
    x for x in (T + "/../programm", T + "/..") if os.path.exists(x + "/ampsteuerung.py")
)
P = "54675,54454,54455"
PORT = 8771
U = "http://127.0.0.1:%d" % PORT


def start(extra=()):
    D = tempfile.mkdtemp()
    Z = D + "/z"
    shutil.copytree(Q, Z, ignore=shutil.ignore_patterns("daten", "test", "__pycache__"))
    a = subprocess.Popen(
        [sys.executable, T + "/sim_start.py", P],
        stdout=open("/tmp/zsim.log", "w"),
        stderr=subprocess.STDOUT,
    )
    time.sleep(1)
    b = prog(Z)
    return a, b, Z


def prog(Z, fest=True):
    e = (
        ["--cvr", "127.0.0.1", "--cvr", "127.0.0.2", "--ipd", "127.0.0.3", "--ipd", "127.0.0.4"]
        if fest
        else []
    )
    return subprocess.Popen(
        [sys.executable, Z + "/ampsteuerung.py", "--port", str(PORT), "--kein-browser", "--test", P]
        + e,
        stdout=open("/tmp/zprog.log", "a"),
        stderr=subprocess.STDOUT,
    )


def post(u, **d):
    q = urllib.request.Request(U + u, json.dumps(d).encode(), {"X-Amp": "1"})
    try:
        return json.load(urllib.request.urlopen(q, timeout=30))
    except urllib.error.HTTPError as e:
        return json.load(e)


def get(u):
    return json.load(urllib.request.urlopen(U + u, timeout=5))


st = lambda: get("/stand")


def amp(i):
    return next(a for a in st()["amps"] if a["id"] == i)


def warte(f, s=15):
    e = time.time() + s
    while time.time() < e:
        try:
            if f():
                return True
        except (OSError, KeyError, TypeError, StopIteration):
            pass
        time.sleep(0.1)
    return False


def auftrag(u, **d):
    r = post(u, **d)
    if "nr" not in r:
        return r
    while 1:
        s = get("/auftrag")
        if s["fertig"]:
            return s
        time.sleep(0.05)


gut = [0, 0]


def t(n, b, x=""):
    gut[0 if b else 1] += 1
    print("ok    " if b else "FEHLER", n, "" if b else str(x)[:600], flush=True)


fertig = lambda: all(not a["warten"] and not a["fehler"] and a["ist"] for a in st()["amps"])
