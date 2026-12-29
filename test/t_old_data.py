# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Groups, saved states, amplifiers and settings of version 3.1 must keep working."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time

import lauf

CVR = "CVR 127.0.0.1"
IPD = "IPD 127.0.0.3"
FLAT = [{"hz": hz, "db": 0.0, "q": 1.4} for hz in (100, 400, 1600, 6400)]
GROUPS = {"Main": [f"{CVR}/{i}" for i in range(4)], "Delay": [f"{IPD}/0", f"{IPD}/1"]}
AMPS = [
    {"typ": "CVR", "ip": "127.0.0.1", "name": "Main links"},
    {"typ": "IPD", "ip": "127.0.0.3", "name": "Delay"},
    {"typ": "CVR", "ip": "127.0.0.9", "name": "Fehlt"},
]


def old_group(channels):
    """As stored by 3.1. Version 2 had no balance yet."""
    return {
        "kanaele": channels,
        "seite": "A",
        "A": [{"hz": 315, "db": -3.0, "q": 1.4}, *FLAT[1:]],
        "B": FLAT,
        "ein": True,
        "gain": 0.0,
        "basis": {},
        "eq_benutzt": True,
    }


def write(folder, name, content):
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(content, file)


def write_old_data(folder):
    write(folder, "daten/gruppen.json", GROUPS)
    write(folder, "daten/anlage.json", AMPS)
    write(folder, "daten/einstellungen.json", {"netz": False})
    amps = {
        CVR: {"preset": "Anderes", "werte": {"gain/0": -6.0}, "physisch": {}},
        "CVR 127.0.0.8": {"preset": "x", "werte": {}, "physisch": {}},
    }
    groups = {name: old_group(channels) for name, channels in GROUPS.items()}
    state = {"zeit": "2026-12-29 12:00", "gruppen": groups, "amps": amps}
    write(folder, "daten/staende/Soundcheck.json", state)
    preset = {"format": "tmf-preset/1", "teil": "eq", "amp": "CVR", "name": "A", "daten": {}}
    write(folder, "bibliothek/Eigene/A.json", preset)


def test(folder):
    os.environ["AMPSTEUERUNG_DATEN"] = folder
    program = lauf.prog(lauf.Q, fest=False)
    try:
        lauf.t("starts", lauf.warte(lambda: len(lauf.st()["amps"]) == 3, 15))
        lauf.t("connects", lauf.warte(lambda: lauf.amp(CVR)["ist"] and lauf.amp(IPD)["ist"], 25))
        state = lauf.st()
        groups = {name: group["kanaele"] for name, group in state["regie"]["gruppen"].items()}
        lauf.t("groups", groups == GROUPS, groups)
        names = [amp["name"] for amp in state["amps"]]
        lauf.t("a missing amplifier keeps its name", names[2] == "Fehlt", names)
        lauf.t("saved states", state["regie"]["staende"] == ["Soundcheck"], state["regie"])
        lines = lauf.post("/stand/vergleich", name="Soundcheck")["zeilen"]
        lauf.t("compare", len(lines) == 2 and "nicht verbunden" in lines[1], lines)
        lauf.t("load", lauf.post("/stand/laden", name="Soundcheck").get("ok"))
        answer = lauf.post("/gruppe/gain", gruppe="Main", wert=-3)
        lauf.t("a group without balance still works", answer.get("ok"), answer)
        answer = lauf.post("/bib/laden", pfad="Eigene/A.json")
        lauf.t("library", answer.get("teil") == "eq", answer)
    finally:
        program.send_signal(signal.SIGTERM)
        program.wait(20)


def main():
    simulator = subprocess.Popen(
        [sys.executable, os.path.join(lauf.T, "sim_start.py"), lauf.P], stdout=subprocess.DEVNULL
    )
    time.sleep(1)
    try:
        with tempfile.TemporaryDirectory() as folder:
            write_old_data(folder)
            test(folder)
    finally:
        simulator.kill()
    print("GESAMT", lauf.gut)


main()
