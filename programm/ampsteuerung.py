#!/usr/bin/env python3
# Ampsteuerung - control program for CVR DSP-3004 and IPD 2400
# Copyright (C) 2026 Tobias McFadden
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""Start of the program: python3 ampsteuerung.py opens http://localhost:8770

  --netz               opens the page to phones and other computers
  --cvr IP, --ipd IP   fixed addresses in addition to the automatic search

Needs Python 3.8 or newer and no packages. The CVR software and IntelliDrive have to be closed.
The program is ended on its page. Groups, readings, backups and the password are in "daten".
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ampcontrol.server.app import start  # noqa: E402  needs the path above

VERSION = "3.8"

_running_apps = []


def main():
    start(VERSION, on_start=_running_apps.append)


def stop():
    """End the program from another thread. Used by the Android app."""
    for app in _running_apps:
        app.end_event.set()


if __name__ == "__main__":
    main()
