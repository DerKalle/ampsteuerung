# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Preset formats: nothing may get lost when presets are read, written and converted."""

import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("AMP_PROGRAMM") or os.path.join(HERE, "..", "programm"))

from ampcontrol.formats import conversion, cvr, ipd, library  # noqa: E402
from ampcontrol.formats.common import PresetError, read_template  # noqa: E402
from ampcontrol.formats.files import open_file, save_file  # noqa: E402

counts = {"ok": 0, "failed": 0}


def check(name, is_ok, details=""):
    counts["ok" if is_ok else "failed"] += 1
    print("ok    " if is_ok else "FEHLER", name, "" if is_ok else str(details)[:400])


def raises(action, text):
    try:
        action()
    except PresetError as error:
        return text in str(error)
    return False


def without_basis(preset):
    return {key: value for key, value in preset.items() if key != "basis"}


def edited(preset):
    """The preset with changes in every kind of field."""
    preset = copy.deepcopy(preset)
    channel = preset["kanaele"][1]
    channel.update(name="Top links", delay=3.21, invert=True, offen=False)
    channel["hp"] = {"an": True, "typ": "LR24", "hz": 95.0}
    channel["eq"][0] = {"an": True, "typ": "Glocke", "hz": 315.0, "db": -4.5, "q": 2.0}
    channel["ein"]["eq"][1] = {"an": True, "typ": "Low Shelf", "hz": 120.0, "db": 3.0, "q": 9.0}
    channel["mix"][0] = {"an": True, "db": -6.0}
    return preset


def test_templates():
    for name in ("empty.sd", "empty.icpreset"):
        data = read_template(name)
        extension = name.split(".")[1]
        preset = open_file(name, data)["preset"]
        written = save_file(preset, extension)
        check(
            f"{name}: unchanged after reading and writing",
            without_basis(preset) == without_basis(open_file(name, written)["preset"]),
        )
        if extension == "sd":
            name_place = slice(
                cvr.PRESET_NAME_OFFSET, cvr.PRESET_NAME_OFFSET + cvr.PRESET_NAME_SIZE
            )
            old, new = bytearray(data), bytearray(written)
            old[name_place] = new[name_place] = b""
            check(f"{name}: byte for byte except the name", old == new)


def test_round_trips():
    for preset, extension in ((cvr.neutral_preset(), "sd"), (ipd.neutral_preset(), "icpreset")):
        preset = edited(preset)
        amp = preset["amp"]
        result = open_file(f"Neu.{extension}", save_file(preset, extension))["preset"]
        check(
            f"{amp}: .{extension} keeps all changes", without_basis(preset) == without_basis(result)
        )
        own = open_file("x.json", save_file(preset, "json"))["preset"]
        check(f"{amp}: .json keeps everything", own == preset)
    box = edited(cvr.neutral_preset())["kanaele"][1]
    read = open_file("Box.sl", save_file({"amp": "CVR", "kanaele": [box]}, "sl"))["daten"]
    check(".sl keeps the box", all(read[key] == box[key] for key in read), read)
    filters = open_file("Box.eq8", save_file({"amp": "CVR", "kanaele": [box]}, "eq8"))["daten"]
    check(".eq8 keeps the filters", all(filters[key] == box[key] for key in filters), filters)


def test_limits():
    preset = cvr.neutral_preset()
    preset["kanaele"][0]["trim"] = 50
    check("CVR: level out of range is refused", raises(lambda: save_file(preset, "sd"), "Trim"))
    preset = cvr.neutral_preset()
    preset["kanaele"][0]["schutz"]["rms_v"] = 90
    check("CVR: RMS limiter above peak is refused", raises(lambda: save_file(preset, "sd"), "RMS"))
    preset = ipd.neutral_preset()
    preset["kanaele"][0]["gain"] = float("nan")
    check("IPD: not a number is refused", raises(lambda: ipd.encode_preset(preset), "Gain"))
    for name in ("a.sd", "a.sl", "a.eq8", "a.icpreset"):
        check(
            f"{name}: damaged file is refused",
            raises(lambda name=name: open_file(name, b"x"), "Keine"),
        )


def test_conversion():
    channel = edited(cvr.neutral_preset())["kanaele"][1]
    channel["eq"][2] = {"an": True, "typ": "Glocke", "hz": 50.0, "db": 15.0, "q": 3.0}
    converted, notes = conversion.convert_channel(channel, "CVR", "IPD")
    levels = [band["db"] for band in converted["eq"] if band["an"]]
    check("15 dB become two bands of 7.5 dB", levels == [-4.5, 7.5, 7.5], levels)
    check("and the user is told", any("zwei Bänder" in note for note in notes), notes)
    limiter = converted["schutz"]
    check("28 V RMS are 28.94 dBV", limiter["komp_dbv"] == 28.94, limiter)
    back, _ = conversion.convert_channel(converted, "IPD", "CVR")
    check("and 28 V again on the CVR", back["schutz"]["rms_v"] == 28.0, back["schutz"])
    check("polarity and delay stay", (back["invert"], back["delay"]) == (True, 3.21), back)


def test_old_library_files():
    """Files as written by version 1.0 to 3.1."""
    channel = {key: value for key, value in cvr.neutral_channel().items() if key != "ein"}
    box = {
        "format": "tmf-box/2",
        "name": "B18_80",
        "messung": None,
        "notiz": "",
        "fassungen": {"CVR": {**channel, "name": "B18_80", "stand": "2026-12-20"}},
    }
    opened = open_file("B18_80.json", json.dumps(box).encode(), "CVR")
    check("box", opened["daten"]["name"] == "B18_80" and opened["amp"] == "CVR", opened)
    part = {"format": "tmf-preset/1", "teil": "eq", "amp": "CVR", "daten": {"eq": channel["eq"]}}
    opened = open_file("Teil.json", json.dumps(part).encode())
    check("part of a channel", (opened["teil"], opened["name"]) == ("eq", "Teil"), opened)
    for format_, kind in (("tmf-amp/1", "amp"), ("tmf-messung/1", "messung")):
        opened = open_file("x.json", json.dumps({"format": format_}).encode())
        check(kind, opened["art"] == kind, opened)
    updated = library.update_box("B18_80", "CVR", channel, box)
    check("updating a box keeps its name", updated["name"] == "B18_80", updated)


for test in (
    test_templates,
    test_round_trips,
    test_limits,
    test_conversion,
    test_old_library_files,
):
    test()
print("GESAMT", list(counts.values()))
sys.exit(1 if counts["failed"] else 0)
