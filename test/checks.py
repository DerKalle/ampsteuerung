# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Prints the result of every check and ends with an exit code.

Also makes `ampcontrol` importable, so import this module before it.
"""

import os
import sys

_MAX_DETAILS = 600
_TEST_FOLDER = os.path.dirname(os.path.abspath(__file__))

PROGRAM_FOLDER = os.environ.get("AMP_PROGRAMM") or os.path.join(_TEST_FOLDER, "..", "programm")
"""Set the variable to test an installed package."""

sys.path.insert(0, PROGRAM_FOLDER)

_counts = {"ok": 0, "failed": 0}


def check(name, is_ok, details=""):
    _counts["ok" if is_ok else "failed"] += 1
    text = f"ok      {name}" if is_ok else f"FAILED  {name}: {str(details)[:_MAX_DETAILS]}"
    print(text, flush=True)


def finish():
    print(f"{_counts['ok']} ok, {_counts['failed']} failed")
    sys.exit(1 if _counts["failed"] or not _counts["ok"] else 0)
