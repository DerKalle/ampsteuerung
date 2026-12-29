# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Folders of the program and of the user, and safe access to files."""

import json
import os
import re
from pathlib import Path

from ..errors import UserError

PROGRAM = Path(__file__).resolve().parents[2]
_USER_FOLDER = Path(os.environ.get("AMPSTEUERUNG_DATEN") or PROGRAM)
"""Set this variable if the program folder is read-only, as on NixOS."""

DATA = _USER_FOLDER / "daten"
MEASUREMENTS = DATA / "messungen"
AUTOMATIC_BACKUPS = DATA / "sicherung"
LIBRARY = _USER_FOLDER / "bibliothek"
AMP_BACKUPS = LIBRARY / "Ampsicherungen"

PRESET_EXTENSIONS = (".sd", ".sl", ".eq8", ".icpreset", ".json")
_MAX_FILE_NAME_LENGTH = 60


def is_preset_file(name):
    return name.lower().endswith(PRESET_EXTENSIONS)


def resolve(relative_path, folder=LIBRARY):
    """Path of a preset file inside the folder. Raises for anything outside."""
    root = os.path.realpath(folder)
    path = os.path.realpath(os.path.join(root, str(relative_path)))
    if not path.startswith(root + os.sep) or not is_preset_file(path):
        raise UserError("Pfad nicht erlaubt")
    return Path(path)


def clean_file_name(text):
    name = re.sub(r"[^\w .+-]", "_", str(text)).strip(" .")[:_MAX_FILE_NAME_LENGTH]
    if not name:
        raise UserError("Bitte einen Namen eingeben")
    return name


def write_file(path, data):
    """Replace a file in one step, so that a power cut never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".neu")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def write_json(path, content, **options):
    write_file(path, json.dumps(content, ensure_ascii=False, **options).encode())


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
