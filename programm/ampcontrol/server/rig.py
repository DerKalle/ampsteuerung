# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""All amplifiers, watched all the time.

New ones are found by themselves. Known ones are remembered, so that a missing one is noticed.
"""

import threading
import time

from ..control.controller import Controller
from ..errors import UserError
from ..protocol import recorder
from ..protocol.cvr import discovery
from ..protocol.cvr.connection import CvrConnector
from ..protocol.cvr.observer import ObservedCvr, observe_cvrs
from ..protocol.environment import environment
from ..protocol.ipd.announcements import IpdListener
from ..protocol.ipd.observer import POWER_ON_COMMAND, ObservedIpd
from ..protocol.observed_amp import UNKNOWN
from ..storage import describe_fault, sync_recent_files, try_all, write_json
from .paths import DATA, read_json

_SEARCH_SECONDS = 1.2
_FAST_SEARCH_PAUSE_S = 4
_SEARCH_PAUSE_S = 30
_START_PHASE_S = 20
_NO_IPD_HINT_AFTER_S = 15
_MAX_SINGLE_SEARCHES = 5
_FROM_COMPUTER = " (vom PC)"
"""Marks a preset that is only in the working memory of the amplifier."""

_OBSERVED_TYPES = {"CVR": ObservedCvr, "IPD": ObservedIpd}


class Rig:
    _path = DATA / "anlage.json"

    def __init__(self, *, listens_for_ipds=True):
        """listens_for_ipds: False in the simulator, where only fixed addresses are used."""
        self.amps = []
        self.controller = Controller(str(DATA))
        self.is_searching = False
        self.search_fault = ""
        self.stop_event = threading.Event()
        self._lock = threading.RLock()
        self._start_time = time.time()
        self._stored = None
        self._single_searches = 0
        self._added_by_hand = set()
        # {amp: [preset name the amplifier reported then, name of the preset we sent]}.
        # The amplifier goes on naming its last slot after a preset was sent.
        self._sent_presets = {}
        self._connect_cvr = CvrConnector(environment.cvr_answer_port, environment.cvr_port)
        self._listener = IpdListener() if listens_for_ipds else None
        # The setup uses the same ones, because every port can be opened only once
        environment.connect_cvr = self._connect_cvr
        environment.ipd_listener = self._listener

    # ---------- List ----------

    def find(self, amp_type, ip):
        return next((amp for amp in self.amps if amp.amp_type == amp_type and amp.ip == ip), None)

    def find_by_id(self, id_):
        return next((amp for amp in self.amps if f"{amp.amp_type} {amp.ip}" == id_), None)

    def add(self, amp_type, ip, name=UNKNOWN):
        with self._lock:
            if self.find(amp_type, ip):
                return
            amp = _OBSERVED_TYPES[amp_type](ip)
            amp.known_name = name
            self.controller.add_amp(amp)
            self.amps = [*self.amps, amp]
            if amp_type == "IPD":
                threading.Thread(target=amp.run, daemon=True).start()

    def add_by_hand(self, amp_type, ip):
        self.add(amp_type, ip)
        self._added_by_hand.add(self.find(amp_type, ip))
        self.store()

    def remove(self, amp):
        with self._lock:
            amp.is_ended = True
            self.amps = [other for other in self.amps if other is not amp]
            self.controller.remove_amp(amp)
            self.store()

    def name_of(self, amp):
        """Current name, else the last known one, else ''."""
        name = amp.name if amp.name != UNKNOWN else amp.known_name
        return "" if name == UNKNOWN else name

    def set_name(self, amp, name):
        amp.name = amp.known_name = name

    def store(self):
        entries = [
            {"typ": amp.amp_type, "ip": amp.ip, "name": self.name_of(amp) or UNKNOWN}
            for amp in self.amps
            if amp.last_seen or self.name_of(amp) or amp in self._added_by_hand
        ]
        if entries != self._stored:
            write_json(self._path, entries, indent=1)
            self._stored = entries

    def _add_stored(self):
        try:
            for entry in read_json(self._path):
                if entry["typ"] in _OBSERVED_TYPES:
                    self.add(entry["typ"], entry["ip"], entry.get("name", UNKNOWN))
        except (OSError, ValueError, KeyError, TypeError):
            pass  # First start or damaged file: the search finds the amplifiers again

    # ---------- Watching ----------

    def start(self, fixed_addresses):
        """fixed_addresses: [(type, ip)], added to those that are found."""
        self._add_stored()
        for amp_type, ip in fixed_addresses:
            self.add(amp_type, ip)

        def current_cvrs():
            return [amp for amp in self.amps if amp.amp_type == "CVR"]

        def current_amps():
            return self.amps

        tasks = (
            (observe_cvrs, current_cvrs, self._connect_cvr, self.stop_event),
            (recorder.record, current_amps, self.controller, str(DATA), self.stop_event),
            (self._search_regularly,),
        )
        for work, *arguments in tasks:
            threading.Thread(target=work, args=arguments, daemon=True).start()

    # ---------- Search ----------

    def _add_announced_ipds(self):
        for ip in self._listener.find_ipds():
            self.add("IPD", ip)

    def _find_cvrs(self):
        found = discovery.search(self._connect_cvr(), _SEARCH_SECONDS)
        is_any_known = any(amp.amp_type == "CVR" for amp in self.amps)
        if found or is_any_known or self._single_searches >= _MAX_SINGLE_SEARCHES:
            return found
        # Some networks block broadcasts, so ask every address (REVIEW R-73). Not for ever.
        self._single_searches += 1
        return discovery.search_each_address(self._connect_cvr())

    def search(self):
        """Ask all networks once. Does not disturb the running observation."""
        faults = []
        self.is_searching = True
        try:
            if self._listener:
                if self._listener.fault:
                    faults.append(self._listener.fault)
                self._add_announced_ipds()
                for ip, name in self._find_cvrs().items():
                    self.add("CVR", ip, name or UNKNOWN)
        except (UserError, OSError) as error:
            faults.append(str(error))
        finally:
            self.is_searching = False
            self.search_fault = " ".join(faults)
        self.store()

    def search_thoroughly(self):
        self._single_searches = 0
        self.search()

    def _search_regularly(self):
        while not self.stop_event.is_set():
            try:
                self.search()
            except Exception as error:  # noqa: BLE001  the search must go on
                self.search_fault = str(error)
            is_starting = time.time() - self._start_time < _START_PHASE_S
            is_any_present = any(amp.last_seen for amp in self.amps)
            is_settled = is_any_present and not self.search_fault and not is_starting
            self.stop_event.wait(_SEARCH_PAUSE_S if is_settled else _FAST_SEARCH_PAUSE_S)

    # ---------- Presets sent by the program ----------

    def remember_sent_preset(self, amp, name):
        self._sent_presets[amp] = [None, name]

    def forget_sent_preset(self, amp):
        self._sent_presets.pop(amp, None)

    def sent_preset_name(self, amp):
        """Name of the preset we sent last, None if the amplifier plays one of its own."""
        sent = self._sent_presets.get(amp)
        return sent[1] if sent and sent[1] else None

    def _update_sent_preset(self, amp):
        """Another reported name means that somebody loaded a slot of the amplifier."""
        if not self.sent_preset_name(amp) or not amp.is_ready or amp.is_borrowed:
            return None
        sent = self._sent_presets[amp]
        sent[0] = sent[0] or amp.preset
        if sent[0] != amp.preset:
            self.forget_sent_preset(amp)
            return None
        return sent[1]

    # ---------- State ----------

    def _describe_amp(self, amp):
        state = amp.describe()
        state["name"] = self.name_of(amp)
        sent_name = self._update_sent_preset(amp)
        if sent_name:
            state["preset"] = sent_name + _FROM_COMPUTER
        return state

    def _hears_no_ipd(self):
        """No announcement of any IPD arrives, probably because of a firewall."""
        return bool(
            self._listener
            and not self._listener.has_heard_any
            and time.time() - self._start_time > _NO_IPD_HINT_AFTER_S
            and not any(amp.amp_type == "IPD" and amp.last_seen for amp in self.amps)
        )

    def describe(self):
        return {
            "amps": [self._describe_amp(amp) for amp in self.amps],
            "regie": self.controller.describe(),
            "sucht": self.is_searching,
            "fehler": self.search_fault,
            "ohne_ipd": self._hears_no_ipd(),
        }

    # ---------- End ----------

    def _reset_values(self):
        """Take back everything set here. Returns the names of amplifiers where that failed."""
        for amp in self.amps:
            if amp.is_preparing_standby:  # A standby that is being prepared would drop the values
                for name in amp.mute_names():  # Cancelling it must not open anything
                    amp.set_wanted(name, 1)
                amp.command = POWER_ON_COMMAND
                while amp.is_preparing_standby:
                    time.sleep(0.05)
            amp.reset()
        end = time.time() + 15
        while time.time() < end and any(amp.pending_names() for amp in self.amps):
            time.sleep(0.1)
        states = [(amp, amp.describe()) for amp in self.amps if amp.initial]
        return [amp.display_name() for amp, state in states if state["warten"] or state["fehler"]]

    def shut_down(self, *, reset):
        """Close all connections, whatever happens before.

        Returns the names of amplifiers that could not be reset, and why a file was not written.
        """
        try:
            failed = self._reset_values() if reset else []
            faults = try_all(
                lambda: self.controller.write_files(now=True), self.store, sync_recent_files
            )
        finally:
            self._close_connections()
        return failed, describe_fault(faults[0]) if faults else ""

    def _close_connections(self):
        self.stop_event.set()
        for amp in self.amps:
            amp.is_ended = True
        for amp in self.amps:
            if amp.amp_type == "IPD":
                amp.released.wait(3)
        self._connect_cvr.shut_down()
