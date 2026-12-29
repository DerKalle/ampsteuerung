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
"""Called by ProgramService.java."""

import sys


def run(folder):
    """Returns the fault that ended the program, or ''."""
    sys.path.insert(0, folder)
    sys.argv = ["ampsteuerung.py", "--kein-browser"]
    import ampsteuerung

    try:
        ampsteuerung.main()
    except SystemExit as error:
        return str(error.code or "")
    return ""


def stop():
    program = sys.modules.get("ampsteuerung")
    if program:
        program.stop()
