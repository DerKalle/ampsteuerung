# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Only one program may use a data folder, otherwise each one overwrites the files of the other."""

import os

if os.name == "nt":
    import msvcrt
else:
    import fcntl

_FILE_NAME = "programm.lock"


def _lock(file):
    if os.name == "nt":
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


def claim(folder):
    """Returns an open file that holds the lock until it is closed, None if another program has it.

    The system also frees it after a crash, so the file itself can stay.
    """
    file = open(folder / _FILE_NAME, "ab")  # noqa: SIM115  open until the end of the program
    try:
        _lock(file)
    except (BlockingIOError, PermissionError):
        file.close()
        return None
    except OSError:
        pass  # Some network drives cannot lock. The program worked there before, too
    return file
