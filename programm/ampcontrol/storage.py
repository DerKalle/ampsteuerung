# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Writes files so that a crash or a power cut never leaves half a file."""

import json
import os
from pathlib import Path


def write_file(path, data):
    """Replace a file in one step, so that a power cut never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".neu")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def write_json(path, content, **options):
    write_file(path, json.dumps(content, ensure_ascii=False, **options).encode())
