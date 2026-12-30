# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Jobs that take several seconds. Only one runs at a time; the page polls the progress."""

import threading
import traceback

from ..errors import UserError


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
