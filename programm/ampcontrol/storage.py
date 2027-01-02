# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Writes files so that a crash or a power cut never leaves half a file."""

import contextlib
import errno
import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

_TEMPORARY = re.compile(r".+\.[0-9a-f]{8}\.neu")
_PRIVATE_MODE = 0o600
_USUAL_MODE = 0o666  # Minus the umask of the user
_REPLACE_ATTEMPTS = 5
_REPLACE_PAUSE_S = 0.02

_unsynced_paths = set()
_unsynced_lock = threading.Lock()


def _write_temporary(path, data, mode, *, is_durable):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    with open(os.open(path, flags, mode), "wb") as file:
        file.write(data)
        if is_durable:
            file.flush()
            os.fsync(file.fileno())


def _replace(source, target):
    """Windows refuses this while somebody reads the target, for example a virus scanner."""
    for _ in range(_REPLACE_ATTEMPTS - 1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            time.sleep(_REPLACE_PAUSE_S)
    os.replace(source, target)


def write_file(path, data, *, is_durable=True, is_private=False):
    """Replace a file in one step, so that a power cut never leaves half a file.

    is_durable: wait until the data is on the disk, up to 0.1 s on slow ones. Without it call
    sync_recent_files() soon.
    is_private: other users of this computer cannot read the file.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Two threads can write the same file, so each one needs its own temporary file
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(4)}.neu")
    mode = _PRIVATE_MODE if is_private else _USUAL_MODE
    try:
        _write_temporary(temporary, data, mode, is_durable=is_durable)
        _replace(temporary, path)
    except OSError:
        with contextlib.suppress(OSError):  # It may not exist. The first fault is the real one
            os.remove(temporary)
        raise
    if not is_durable:
        with _unsynced_lock:
            _unsynced_paths.add(path)


def write_json(path, content, *, is_durable=True, **options):
    data = json.dumps(content, ensure_ascii=False, **options).encode()
    write_file(path, data, is_durable=is_durable)


def sync_recent_files():
    """Bring to the disk what was written with is_durable=False."""
    with _unsynced_lock:
        paths = list(_unsynced_paths)
        _unsynced_paths.clear()
    for path in paths:
        # Windows cannot sync a file that is only read. Somebody may have deleted it meanwhile
        with contextlib.suppress(FileNotFoundError), open(path, "r+b") as file:
            os.fsync(file.fileno())


def remove_leftovers(folder):
    """Delete temporary files of a program that was killed while writing."""
    for parent, _, names in os.walk(folder):
        for name in filter(_TEMPORARY.fullmatch, names):
            with contextlib.suppress(OSError):  # It only takes up space
                os.remove(os.path.join(parent, name))


def _old_version_path(path):
    """Unused name, so that an older version is never overwritten."""
    timestamp = time.strftime("%y%m%d_%H%M%S")
    candidate = Path(f"{path}.{timestamp}.alt")
    number = 1
    while candidate.exists():
        number += 1
        candidate = Path(f"{path}.{timestamp}_{number}.alt")
    return candidate


def keep_old_version(path):
    """Copy a file that is about to be replaced. The file itself stays until then."""
    shutil.copy2(path, _old_version_path(path))


def hide_file(path):
    """Instead of deleting, so that the user can bring it back by hand."""
    os.replace(path, _old_version_path(path))


def try_all(*steps):
    """Run every writing step, also after one has failed. Returns the faults."""
    faults = []
    for step in steps:
        try:
            step()
        except OSError as error:
            faults.append(error)
    return faults


def describe_fault(error):
    """German text for the user."""
    is_full = error.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", None))
    return "Der Datenträger ist voll" if is_full else str(error)
