# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""All amplifiers, watched all the time.

New ones are found by themselves. Known ones are remembered, so that a missing one is noticed.
"""

import threading
import time

import geraete
import live
import netz

from ..control.controller import Controller
from .paths import DATA, read_json, write_json

_UNKNOWN = "?"
_SEARCH_SECONDS = 1.2
_FAST_SEARCH_PAUSE_S = 4
_SEARCH_PAUSE_S = 30
_START_PHASE_S = 20
_NO_IPD_HINT_AFTER_S = 15
_MAX_SINGLE_SEARCHES = 5
_POWER_ON_COMMAND = 5
_FROM_COMPUTER = " (vom PC)"
"""Marks a preset that is only in the working memory of the amplifier."""


class Rig:
    _path = DATA / "anlage.json"

    def __init__(self):
        self.amps = []
        self.controller = Controller(str(DATA))
        self.is_searching = False
        self.search_fault = ""
        self.stop_event = threading.Event()
        self._lock = threading.RLock()
        self._start_time = time.time()
        self._stored = None
        self._single_searches = 0
        self._last_names = {}  # {amp: name}, known even while the amplifier is missing
        self._added_by_hand = set()
        # {amp: [preset name the amplifier reported then, name of the preset we sent]}.
        # The amplifier goes on naming its last slot after a preset was sent.
        self._sent_presets = {}
        self.connection = netz.Zugang(geraete.PORTS["pc"], geraete.PORTS["cvr"])
        geraete.VERBINDEN = self.connection
        self._listener = None
        if geraete.PORTS["ansage"]:
            self._listener = netz.Lauscher()
            # Setup and live connection use the same listener, the port can be opened only once
            geraete.L.suchen = self._listener.suchen

    # ---------- List ----------

    def find(self, amp_type, ip):
        return next((amp for amp in self.amps if amp.typ == amp_type and amp.ip == ip), None)

    def find_by_id(self, id_):
        return next((amp for amp in self.amps if f"{amp.typ} {amp.ip}" == id_), None)

    def add(self, amp_type, ip, name=_UNKNOWN):
        with self._lock:
            if self.find(amp_type, ip):
                return
            if amp_type == "CVR":
                amp = live.Cvr(ip)
            else:
                amp = live.Ipd(ip, geraete.PORTS["ipd"], geraete.PORTS["ansage"])
            self._last_names[amp] = name
            self.controller.add_amp(amp)
            self.amps = [*self.amps, amp]
            if amp_type == "IPD":
                threading.Thread(target=amp.lauf, daemon=True).start()

    def add_by_hand(self, amp_type, ip):
        self.add(amp_type, ip)
        self._added_by_hand.add(self.find(amp_type, ip))
        self.store()

    def remove(self, amp):
        with self._lock:
            amp.ende = True
            self.amps = [other for other in self.amps if other is not amp]
            self.controller.remove_amp(amp)
            self.store()

    def name_of(self, amp):
        """Current name, else the last known one, else ''."""
        name = amp.name if amp.name != _UNKNOWN else self._last_names.get(amp, _UNKNOWN)
        return "" if name == _UNKNOWN else name

    def set_name(self, amp, name):
        amp.name = name
        self._last_names[amp] = name

    def store(self):
        entries = [
            {"typ": amp.typ, "ip": amp.ip, "name": self.name_of(amp) or _UNKNOWN}
            for amp in self.amps
            if amp.letzte or self.name_of(amp) or amp in self._added_by_hand
        ]
        if entries != self._stored:
            write_json(self._path, entries, indent=1)
            self._stored = entries

    def _add_stored(self):
        try:
            for entry in read_json(self._path):
                if entry["typ"] in geraete.KLASSE:
                    self.add(entry["typ"], entry["ip"], entry.get("name", _UNKNOWN))
        except (OSError, ValueError, KeyError, TypeError):
            pass  # First start or damaged file: the search finds the amplifiers again

    # ---------- Watching ----------

    def start(self, fixed_addresses):
        """fixed_addresses: [(type, ip)], added to those that are found."""
        self._add_stored()
        for amp_type, ip in fixed_addresses:
            self.add(amp_type, ip)

        def current_cvrs():
            return [amp for amp in self.amps if amp.typ == "CVR"]

        def current_amps():
            return self.amps

        tasks = (
            (live.cvr_lauf, current_cvrs, self.connection, self.stop_event),
            (live.aufzeichnen, current_amps, self.controller, str(DATA), self.stop_event),
            (self._search_regularly,),
        )
        for work, *arguments in tasks:
            threading.Thread(target=work, args=arguments, daemon=True).start()

    # ---------- Search ----------

    def _add_announced_ipds(self):
        for ip, announcement in self._listener.alle().items():
            if announcement.get("typ_bekannt"):
                self.add("IPD", ip)

    def _find_cvrs(self):
        found = geraete.C.suchen(self.connection(), _SEARCH_SECONDS)
        is_any_known = any(amp.typ == "CVR" for amp in self.amps)
        if found or is_any_known or self._single_searches >= _MAX_SINGLE_SEARCHES:
            return found
        # Some networks block broadcasts, so ask every address (REVIEW R-73). Not for ever.
        self._single_searches += 1
        return geraete.C.einzeln_suchen(self.connection())

    def search(self):
        """Ask all networks once. Does not disturb the running observation."""
        faults = []
        self.is_searching = True
        try:
            if self._listener:
                if self._listener.fehler:
                    faults.append(self._listener.fehler)
                self._add_announced_ipds()
                for ip, info in self._find_cvrs().items():
                    self.add("CVR", ip, info.get("name") or _UNKNOWN)
        except (SystemExit, OSError) as error:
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
            is_any_present = any(amp.letzte for amp in self.amps)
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
        is_read = amp.gelesen if amp.typ == "CVR" else amp.bereit
        if not self.sent_preset_name(amp) or not is_read or amp.leih:
            return None
        sent = self._sent_presets[amp]
        sent[0] = sent[0] or amp.preset
        if sent[0] != amp.preset:
            self.forget_sent_preset(amp)
            return None
        return sent[1]

    # ---------- State ----------

    def _describe_amp(self, amp):
        state = amp.stand()
        state["name"] = self.name_of(amp)
        sent_name = self._update_sent_preset(amp)
        if sent_name:
            state["preset"] = sent_name + _FROM_COMPUTER
        return state

    def _hears_no_ipd(self):
        """No announcement of any IPD arrives, probably because of a firewall."""
        return bool(
            self._listener
            and not self._listener.da
            and time.time() - self._start_time > _NO_IPD_HINT_AFTER_S
            and not any(amp.typ == "IPD" and amp.letzte for amp in self.amps)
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
            if amp.vorb:  # A standby that is being prepared would drop the values
                amp.befehl = _POWER_ON_COMMAND
                while amp.vorb:
                    time.sleep(0.05)
            amp.zurueck()
        end = time.time() + 15
        while time.time() < end and any(amp.offen() for amp in self.amps):
            time.sleep(0.1)
        states = [(amp, amp.stand()) for amp in self.amps if amp.start]
        return [amp.anzeige() for amp, state in states if state["warten"] or state["fehler"]]

    def shut_down(self, *, reset):
        """Close all connections. Returns the names of amplifiers that could not be reset."""
        failed = self._reset_values() if reset else []
        self.controller.write_log(now=True)
        self.store()
        self.stop_event.set()
        for amp in self.amps:
            amp.ende = True
        for amp in self.amps:
            if amp.typ == "IPD":
                amp.frei.wait(3)
        self.connection.schluss()
        return failed
