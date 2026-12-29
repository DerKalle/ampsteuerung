# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Live connection of the setup page to one CVR."""

import threading

from ..errors import UserError
from ..protocol.cvr.live_connection import LiveConnection
from .amp_actions import parse_address


class LiveSession:
    def __init__(self, rig, jobs):
        self._rig = rig
        self._jobs = jobs
        self._lock = threading.Lock()
        self._connection = None

    @property
    def connection(self):
        """The running connection or None. It ends by itself when no page asks any more."""
        is_running = self._connection and not self._connection.is_ended
        return self._connection if is_running else None

    def is_live(self, ip):
        return bool(self.connection) and self.connection.ip == ip

    def _require_connection(self):
        connection = self.connection
        if not connection:
            raise UserError("Live ist beendet")
        return connection

    def start(self, request):
        _, ip = parse_address({"amp": "CVR", "ip": request["ip"]})
        with self._lock:
            if not self.connection:
                self._jobs.require_idle()
                self._connection = LiveConnection(ip)
                amp = self._rig.find("CVR", ip)
                if amp:
                    amp.is_live_in_setup = True
            elif not self.is_live(ip):
                raise UserError(f"Live läuft schon mit {self.connection.ip}")
        return self.read()

    def read(self, _=None):
        """Preset in the amplifier, and as it was when the connection started."""
        document = dict(self._require_connection().read_document())
        amp = self._rig.find("CVR", document["ip"])
        if amp:
            document["name"] = self._rig.name_of(amp)
            sent_name = self._rig.sent_preset_name(amp)
            if sent_name:
                document["doc"] = {**document["doc"], "name": sent_name}
                document["anfang"] = {**document["anfang"], "name": sent_name}
        return document

    def write(self, request):
        is_confirmed = bool(request.get("ja"))
        connection = self._require_connection()
        return {"nr": connection.write(request["preset"], request["nr"], is_confirmed=is_confirmed)}

    def status(self):
        connection = self.connection
        return connection.describe() if connection else {"aktiv": False}

    def end(self, _=None):
        connection = self.connection
        if connection:
            connection.stop()
            for amp in self._rig.amps:
                amp.is_live_in_setup = False
        return {"ok": True}
