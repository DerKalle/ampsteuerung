# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Jobs that take several seconds. Only one runs at a time; the page polls the progress."""

import threading
import time
import traceback

from ..errors import UserError
from ..protocol.environment import environment

_MAX_WAIT_AT_END_S = 120
"""Saving a slot of the IPD takes up to 60 s."""


class JobRunner:
    def __init__(self):
        self._lock = threading.Lock()
        self.state = {"nr": 0, "fertig": True}
        """Answer to /auftrag."""

    @property
    def is_busy(self):
        return not self.state["fertig"]

    def require_idle(self):
        if self.is_busy:
            raise UserError("Es läuft noch ein Auftrag an der Endstufe")

    def finish(self):
        """Before the program ends. A job that stops half-way could leave outputs open."""
        environment.is_ending = True
        end = time.monotonic() + _MAX_WAIT_AT_END_S
        while self.is_busy and time.monotonic() < end:
            time.sleep(0.1)

    def start(self, work):
        """Run work(report) in a thread. `report` takes a German text and the progress 0 to 1."""
        with self._lock:
            self.require_idle()
            state = {
                "nr": self.state["nr"] + 1,
                "fertig": False,
                "text": "Verbinde",
                "anteil": 0,
            }
            self.state = state
        threading.Thread(target=self._run, args=(work, state), daemon=True).start()
        return {"nr": state["nr"]}

    @staticmethod
    def _run(work, state):
        def report(text, progress=0):
            state.update(text=text, anteil=round(max(0, min(1, progress)), 2))

        try:
            state["ergebnis"] = work(report)
        except UserError as error:
            state["fehler"] = str(error)
        except BaseException as error:  # noqa: BLE001  a job must never stay unfinished
            traceback.print_exc()
            state["fehler"] = f"Unerwarteter Fehler: {str(error) or type(error).__name__}"
        state["fertig"] = True
