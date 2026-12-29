# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Reads and writes preset files of all supported kinds."""

import json
import re

from . import cvr, cvr_box, ipd, library
from .common import PresetError
from .measurement import MEASUREMENT_FORMAT


def _open_sd(data, name, _):
    return {"preset": cvr.read_preset(data, name)}


def _open_icpreset(data, name, _):
    return {"preset": ipd.read_file(data, name)}


def _open_sl(data, name, _):
    first, *others = cvr_box.read_box(data)
    return {"teil": "kanal", "amp": "CVR", "name": name, "daten": first, "weitere": others}


def _open_eq8(data, name, _):
    return {"teil": "eq8", "amp": "CVR", "name": name, "daten": cvr_box.read_filter_file(data)}


def _open_json(data, name, wanted_amp):
    content = json.loads(data.decode("utf-8"))
    format_ = content.get("format")
    if format_ == library.BOX_FORMAT:
        return library.read_box(content, wanted_amp)
    if format_ == MEASUREMENT_FORMAT:
        return {"art": "messung", "inhalt": content}
    if format_ == library.BACKUP_FORMAT:
        return {"art": "amp", "inhalt": content}
    content = library.read_own_format(data)
    if "teil" not in content:
        return {"preset": content}
    return {
        "teil": content["teil"],
        "amp": content["amp"],
        "name": content.get("name", name),
        "daten": content["daten"],
    }


_READERS = {
    "sd": _open_sd,
    "icpreset": _open_icpreset,
    "sl": _open_sl,
    "eq8": _open_eq8,
    "json": _open_json,
}


def open_file(file_name, data, wanted_amp=None):
    """Any supported file -> {"preset"}, {"teil", "amp", "daten"} or {"art", "inhalt"}."""
    extension = file_name.lower().rsplit(".", 1)[-1]
    name = re.sub(r"\.[^.]+$", "", file_name.replace("\\", "/").split("/")[-1])
    if extension not in _READERS:
        raise PresetError(
            f"Dateityp .{extension} kenne ich nicht (geht: .sd, .sl, .eq8, .icpreset, .json)"
        )
    return _READERS[extension](data, name, wanted_amp)


def _write_checked_sd(preset):
    data = cvr.write_preset(preset)
    differences = list(cvr.find_differences(data, preset))
    if differences:
        channel = differences[0][0]
        fields = [field for index, field, _ in differences if index == channel]
        raise PresetError(f"Selbstprüfung: Kanal {channel + 1}, {', '.join(fields[:4])}")
    return data


def save_file(preset, kind, channel=0):
    """Preset -> bytes of a file. `kind` is its extension, `channel` counts for .sl and .eq8."""
    if kind == "json":
        data = library.write_own_format(preset)
        library.read_own_format(data)  # Raises if something is missing
        return data
    amp = preset["amp"]
    if amp == "CVR" and kind == "sd":
        return _write_checked_sd(preset)
    if amp == "CVR" and kind == "sl":
        return cvr_box.write_box(preset["kanaele"][channel])
    if amp == "CVR" and kind == "eq8":
        return cvr.write_filters(preset["kanaele"][channel])
    if amp == "IPD" and kind == "icpreset":
        return ipd.write_file(preset)
    raise PresetError(f"Dieses Format passt nicht zu einem {amp}-Preset (vorher umrechnen)")
