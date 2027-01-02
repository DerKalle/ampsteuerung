# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Preset library and measurements on disk."""

import base64
import io
import json
import os
import time
import zipfile

from ..errors import UserError
from ..formats import conversion, cvr, ipd
from ..formats import library as own_formats
from ..formats.files import open_file, save_file
from ..formats.measurement import MEASUREMENT_FORMAT, create_measurement
from ..storage import describe_fault, hide_file, keep_old_version, write_file, write_json
from . import paths

_MAX_LISTED_BACKUPS = 60
_MAX_ZIP_FILES = 2000
_MAX_ZIP_BYTES = 60_000_000
_ZIP_FOLDER = "bibliothek/"
_BACKUP_FOLDER = paths.AMP_BACKUPS.name + "/"
_MAX_NOTE_LENGTH = 500
_IPD_NAME_LENGTH = 16
_MAX_NAMED_FILES = 3


def list_files(folder):
    """[{"pfad", "zeit"}] of all preset files, sorted by path."""
    files = []
    for parent, _, names in os.walk(folder):
        for name in filter(paths.is_preset_file, names):
            path = os.path.join(parent, name)
            changed = time.localtime(os.path.getmtime(path))
            files.append(
                {
                    "pfad": os.path.relpath(path, folder).replace(os.sep, "/"),
                    "zeit": time.strftime("%d.%m.%Y %H:%M", changed),
                }
            )
    return sorted(files, key=lambda file: file["pfad"].lower())


def describe():
    newest_first = list_files(paths.AUTOMATIC_BACKUPS)[::-1]
    return {
        "dateien": list_files(paths.LIBRARY),
        "sicherungen": newest_first[:_MAX_LISTED_BACKUPS],
    }


def _decode(request):
    return base64.b64decode(request["daten"])


# ---------- Whole library as a ZIP file ----------


def export_zip():
    """All presets, to hand them to other technicians. Backups of amplifiers are left out."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in list_files(paths.LIBRARY):
            if not file["pfad"].startswith(_BACKUP_FOLDER):
                archive.write(paths.LIBRARY / file["pfad"], _ZIP_FOLDER + file["pfad"])
    return buffer.getvalue()


def _open_zip(data):
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError):
        raise UserError("Das ist keine ZIP-Datei") from None
    entries = [entry for entry in archive.infolist() if not entry.is_dir()]
    if len(entries) > _MAX_ZIP_FILES or sum(e.file_size for e in entries) > _MAX_ZIP_BYTES:
        raise UserError("Die ZIP-Datei ist zu groß")
    return archive, entries


def _library_path(zip_path):
    path = zip_path.replace("\\", "/")
    if _ZIP_FOLDER in path:
        path = path.split(_ZIP_FOLDER, 1)[1]
    return path if "/" in path else "Eigene/" + path


def _resolve_imported(name):
    """The library is passed on, so a name that Windows cannot store is refused everywhere."""
    if not paths.is_portable(name):
        raise UserError("Name nicht erlaubt")
    return paths.resolve(name)


def _import_file(path, data):
    """Returns the counter to increase. Every different older version is kept as .alt."""
    if not path.exists():
        write_file(path, data)
        return "neu"
    if path.read_bytes() == data:
        return "gleich"
    keep_old_version(path)
    write_file(path, data)
    return "ersetzt"


def import_zip(request):
    archive, entries = _open_zip(_decode(request))
    result = {"neu": 0, "ersetzt": 0, "gleich": 0, "uebergangen": []}
    for entry in entries:
        name = _library_path(entry.filename)
        if not paths.is_preset_file(name) or "__MACOSX" in entry.filename:
            continue
        try:
            path = _resolve_imported(name)
            data = archive.read(entry)
            open_file(path.name, data)
        except Exception:  # noqa: BLE001  one damaged file must not stop the others
            result["uebergangen"].append(name)
            continue
        try:
            result[_import_file(path, data)] += 1
        except OSError as error:  # A full disk, or a name that is too long
            result["uebergangen"].append(f"{name} ({describe_fault(error)})")
    if not result["neu"] + result["ersetzt"] + result["gleich"]:
        skipped = ", ".join(result["uebergangen"][:_MAX_NAMED_FILES])
        reason = f". Übergangen: {skipped}" if skipped else ""
        raise UserError("In der ZIP-Datei ist kein lesbares Preset" + reason)
    return result


# ---------- Presets ----------


def open_uploaded(request):
    return open_file(str(request["name"]), _decode(request))


def open_stored(request):
    folder = paths.AUTOMATIC_BACKUPS if request.get("sicherung") else paths.LIBRARY
    path = paths.resolve(request["pfad"], folder)
    return open_file(path.name, path.read_bytes(), request.get("fuer"))


def _create_file(request):
    """Return (file name, bytes) of a preset or of a part of a channel."""
    if "teil" in request:
        part = {key: request[key] for key in ("teil", "amp", "name", "daten")}
        data = own_formats.write_own_format(part)
        own_formats.read_own_format(data)  # Raises if something is missing
        extension = "json"
    else:
        extension = request["art"]
        data = save_file(request["preset"], extension, int(request.get("kanal", 0)))
    return f"{paths.clean_file_name(request['name'])}.{extension}", data


def download(request):
    name, data = _create_file(request)
    return {"name": name, "daten": base64.b64encode(data).decode()}


def save(request):
    name, data = _create_file(request)
    path = paths.resolve(f"Eigene/{name}")
    if path.exists() and not request.get("ersetzen"):
        return {"vorhanden": name}
    write_file(path, data)
    return {"gespeichert": "Eigene/" + name}


def create_neutral(request):
    is_cvr = request["amp"] == "CVR"
    return {"preset": cvr.neutral_preset() if is_cvr else ipd.neutral_preset()}


def convert(request):
    channel, notes = conversion.convert_channel(request["kanal"], request["von"], request["nach"])
    return {"kanal": channel, "hinweise": notes}


def convert_preset(request):
    preset, notes = conversion.convert_preset(
        request["preset"], request["nach"], [int(index) for index in request["kanaele"]]
    )
    return {"preset": preset, "hinweise": notes}


def check_preset(preset):
    """Raises if the amplifier would not accept a value."""
    if preset["amp"] == "CVR":
        for index, channel in enumerate(preset["kanaele"]):
            cvr.channel_values(channel, index)
    else:
        ipd.encode_preset(preset)


# ---------- Boxes ----------


def _update_ipd_version(name, box):
    """The CVR version leads, the IPD version is calculated from it. Returns a note."""
    if box["fassungen"].get("IPD", {}).get("von_hand"):
        return "Die IPD-Fassung wurde von Hand geändert und bleibt, bitte vergleichen"
    channel = own_formats.read_box(box, "CVR")["daten"]
    converted, notes = conversion.convert_channel(channel, "CVR", "IPD")
    if converted.get("offen") is False:
        # A box cannot store that it must be muted. Without this version, every use converts it
        # again, with the warning
        box["fassungen"].pop("IPD", None)
        return "; ".join(["Keine IPD-Fassung gespeichert", *notes])
    converted["name"] = name[:_IPD_NAME_LENGTH]
    own_formats.update_box(name, "IPD", converted, box)
    return "; ".join(["IPD-Fassung neu berechnet", *notes])


def save_box(request):
    name = paths.clean_file_name(request["name"])
    path = paths.resolve(f"Boxen/{name}.json")
    existing = paths.read_json(path) if path.exists() else None
    if existing and not request.get("ersetzen"):
        return {"vorhanden": name, "fassungen": sorted(existing.get("fassungen", {}))}
    box = own_formats.update_box(
        name,
        request["amp"],
        request["daten"],
        existing,
        measurement=request.get("messung"),
        note=request.get("notiz"),
        by_hand=True,
    )
    note = _update_ipd_version(name, box) if request["amp"] == "CVR" else ""
    write_json(path, box, indent=1)
    return {"gespeichert": "Boxen/" + name, "hinweis": note}


# ---------- Measurements ----------


def _measurement_path(box):
    return paths.resolve(paths.clean_file_name(box) + ".json", paths.MEASUREMENTS)


def _refuse_number(text):
    """NaN and Infinity. The page could not read any measurement because of them."""
    raise ValueError(f"{text} is no number")


def _read_measurement(path):
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=_refuse_number)


def read_measurements():
    """{name: measurement}"""
    result = {}
    for file in list_files(paths.MEASUREMENTS):
        try:
            measurement = _read_measurement(paths.MEASUREMENTS / file["pfad"])
        except (ValueError, OSError, RecursionError):
            continue  # A damaged file only means that this measurement is missing
        if isinstance(measurement, dict) and measurement.get("format") == MEASUREMENT_FORMAT:
            result[file["pfad"][: -len(".json")]] = measurement
    return result


def save_measurement(request):
    path = _measurement_path(request["box"])
    name = path.stem
    if path.exists() and not request.get("ersetzen"):
        return {"vorhanden": name}
    measurement = create_measurement(
        name,
        request["teile"],
        amp=request.get("amp", ""),
        distance_cm=request.get("abstand_cm") or 0,
        note=str(request.get("notiz", ""))[:_MAX_NOTE_LENGTH],
        has_time_reference=request.get("zeitreferenz"),
    )
    write_json(path, measurement, allow_nan=False)
    return {"gespeichert": name, "punkte": len(measurement["punkte"])}


def remove_measurement(request):
    """Only hides the file, so it can be brought back by hand."""
    hide_file(_measurement_path(request["box"]))
    return {"ok": True}
