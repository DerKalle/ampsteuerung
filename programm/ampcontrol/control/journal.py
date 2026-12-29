# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Log of all actions, for the page and as a CSV file."""

import csv
import time

_MAX_ENTRIES = 200
_SHOWN_ENTRIES = 30
_WRITE_DELAY_S = 1.5
"""A slider that is still moving replaces its last entry. So entries are written a bit later."""


class Journal:
    def __init__(self, path):
        self._path = path
        self._entries = []
        self._pending = None  # (date and time, text, clock)

    def add(self, text, *, replace=False):
        """replace: only the last value of a moving slider counts."""
        is_replacing = replace and self._pending
        if is_replacing:
            self._entries.pop()
        else:
            self.write(now=True)
        timestamp = time.strftime("%d.%m.%Y %H:%M:%S")
        time_of_day = timestamp.split(" ")[1]
        self._entries = [*self._entries, [time_of_day, text]][-_MAX_ENTRIES:]
        self._pending = (timestamp, text, time.monotonic())

    def write(self, *, now=False):
        """Append the last entry to the file once it is final."""
        if not self._pending:
            return
        timestamp, text, clock = self._pending
        if not now and time.monotonic() - clock <= _WRITE_DELAY_S:
            return
        try:
            with open(self._path, "a", newline="", encoding="utf-8") as file:
                csv.writer(file, delimiter=";").writerow([timestamp, text])
        except OSError:
            pass  # A full disk or a file open in Excel must not stop the control
        self._pending = None

    def recent(self):
        return self._entries[-_SHOWN_ENTRIES:]
