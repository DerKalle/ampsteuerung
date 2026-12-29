# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Own files of the library (.json): presets, parts of a channel, and boxes.

A box holds the settings for one kind of loudspeaker, with one version for each amplifier type.
"""

import json
import time

from . import cvr, ipd
from .common import PresetError, read_template

PRESET_FORMAT = "tmf-preset/1"
BACKUP_FORMAT = "tmf-amp/1"
BOX_FORMAT = "tmf-box/2"

_AMPS = ("CVR", "IPD")
_PARTS = ("kanal", "eq", "weichen", "limiter", "eingang")
_BOX_FIELDS = ("name", "gain", "trim", "delay", "invert", "aus", "hp", "lp", "eq", "schutz")
_VERSION_INFO = ("stand", "von_hand")


# ---------- Presets and parts ----------


def write_own_format(content):
    document = {"format": PRESET_FORMAT, **content}
    return json.dumps(document, ensure_ascii=False, indent=1).encode()


def _check_part(part):
    is_complete = (
        part["teil"] in _PARTS and part.get("amp") in _AMPS and isinstance(part.get("daten"), dict)
    )
    if not is_complete:
        raise PresetError("Teil-Datei unvollständig")


def read_own_format(data):
    """Preset or part of a channel (with the key "teil"). Raises if incomplete."""
    content = json.loads(data.decode("utf-8"))
    if content.pop("format", None) != PRESET_FORMAT:
        raise PresetError("Unbekannte .json-Datei")
    if "teil" in content:
        _check_part(content)
    elif content.get("amp") == "CVR":
        cvr.write_preset(content)
    else:
        ipd.encode_preset(content)
    return content


# ---------- Boxes ----------


def _pick_box_fields(channel):
    return {field: channel[field] for field in _BOX_FIELDS if field in channel}


def _check_box(amp, box):
    if amp == "CVR":
        cvr.channel_values({**cvr.neutral_channel(), **box})
        return
    preset = ipd.read_file(read_template("empty.icpreset"))
    preset["kanaele"][0].update(box)
    ipd.encode_preset(preset)


def update_box(name, amp, channel, existing=None, *, measurement=None, note=None, by_hand=False):
    """Create a box, or add or replace the version for this amplifier type.

    A version for the IPD that was made by hand is not calculated from the CVR again.
    """
    settings = _pick_box_fields(channel)
    _check_box(amp, settings)
    box = existing or {
        "format": BOX_FORMAT,
        "name": name,
        "messung": None,
        "notiz": "",
        "fassungen": {},
    }
    version = {**settings, "stand": time.strftime("%Y-%m-%d")}
    if amp == "IPD" and by_hand:
        version["von_hand"] = True
    box["fassungen"][amp] = version
    box["messung"] = measurement or box.get("messung")
    box["notiz"] = box.get("notiz", "") if note is None else note
    return box


def read_box(box, wanted_amp=None):
    """Version for the wanted amplifier type, else the other one, which the caller converts."""
    versions = box.get("fassungen") or {}
    amp = next((amp for amp in (wanted_amp, *_AMPS) if amp in versions), None)
    if not amp:
        raise PresetError("Die Box-Datei enthält keine Fassung")
    settings = {key: value for key, value in versions[amp].items() if key not in _VERSION_INFO}
    _check_box(amp, _pick_box_fields(settings))
    return {
        "teil": "kanal",
        "amp": amp,
        "name": box.get("name", ""),
        "daten": settings,
        "messung": box.get("messung"),
        "notiz": box.get("notiz", ""),
        "fassungen": {key: version.get("stand", "") for key, version in versions.items()},
    }
