# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Watches one IPD. Every IPD has its own connection and thread."""

import struct
import time

from ...formats.ipd_addresses import (
    CHANNELS,
    EQ_BANDS,
    OUTPUT,
    PRESET_NAME,
    VALUE_FORMATS,
    Block,
    Member,
)
from ..observed_amp import MAYBE_OPEN_S, POWER_ON_PHASE_S, ObservedAmp
from .addresses import (
    DEVICE_NAME,
    MUTED,
    POWER_ON,
    PRESSED,
    RELEASED,
    STANDBY,
    STATUS,
    decode_text,
    is_protecting,
    is_standby,
)
from .frames import Levels, read_packet, write_packet
from .link import NOT_CONNECTED, IpdLink

_READ_ROUNDS = 12
_MAX_REFUSALS = 30
_CONFIRMATION_S = 0.4
_SILENCE_BEFORE_STANDBY_S = 12
"""Without connection for so long before standby, only then the IPD remembers its mutes (measured
23.12.2026: always after 9 s)."""
_STANDBY_ATTEMPTS = 4
_SETTLING_S = 2
_SUB_MAX_LOW_PASS_HZ = 400
_PEAKING = 128

_MUTES = tuple(f"mute/{channel}" for channel in range(CHANNELS))
_BAND_MEMBERS = {
    "eqdb": Member.DB,
    "eqhz": Member.HZ,
    "eqq": Member.Q,
    "eqtyp": Member.TYPE,
    "eqein": Member.ENABLED,
}
_LEVEL_NAMES = {
    Levels.RAW: "roh",
    Levels.INPUT: "ein",
    Levels.OUTPUT: "aus",
    Levels.INPUT_REDUCTION: "red_ein",
    Levels.REDUCTION: "red",
}
_OUTPUTS = [OUTPUT + channel for channel in range(CHANNELS)]
_REGULAR_QUESTIONS = [
    STATUS,
    PRESET_NAME,
    DEVICE_NAME,
    *((Block.LIMITER, Member.THRESHOLD, output, 0) for output in _OUTPUTS),
    *(
        (Block.LOW_PASS, member, output, 0)
        for output in _OUTPUTS
        for member in (Member.HZ, Member.ENABLED)
    ),
]

STANDBY_COMMAND = "standby"
POWER_ON_COMMAND = "on"
_CANCELLED = "abgebrochen"


def _decode_number(address, data):
    format_, factor = VALUE_FORMATS[address[1]]
    return struct.unpack(format_, data)[0] / factor


def _signed(data):
    return [byte - 256 if byte > 127 else byte for byte in data]


def _level_addresses():
    addresses = {}
    for channel, output in enumerate(_OUTPUTS):
        addresses[f"gain/{channel}"] = (Block.GAIN, Member.DB, output, 0)
        addresses[f"mute/{channel}"] = (Block.MUTE, Member.MUTED, output, 0)
    return addresses


class ObservedIpd(ObservedAmp):
    amp_type = "IPD"
    channel_count = CHANNELS
    RANGES = {
        "gain": (-48, 0, 1),
        "mute": (0, 1, 0),
        "eqdb": (-12, 12, 1),
        "eqhz": (20, 20000, 0),
        "eqq": (0.2, 25, 1),
        "eqtyp": (128, 136, 0),
        "eqein": (0, 1, 0),
    }
    wants_values_in_standby = False

    def __init__(self, ip):
        super().__init__(ip)
        self.command = None
        """STANDBY_COMMAND or POWER_ON_COMMAND, set by the server."""
        self._link = IpdLink(ip, pause_s=0.0)
        self._addresses = _level_addresses()  # Only gain, mute and the EQ bands of the inputs
        self._names = {address: name for name, address in self._addresses.items()}
        self._is_set_up = False
        self._known_preset = None
        self._has_restored_mutes = False
        self._low_passes = {}
        self._poll_count = 0
        self._early_mutes = set()
        """Mutes that were sent while the values are still being read after connecting."""

    @property
    def is_ready(self):
        return self._is_set_up

    def _require_reading(self):
        self._is_set_up = False

    def _note_power_on(self):
        """The setup switched it on. It can still open its outputs, so they are checked again."""
        self.power_on_time = time.perf_counter()
        self._has_restored_mutes = True

    def _forget_preset(self):
        self._known_preset = None

    # ---------- Connection ----------

    def _exchange(self, packet):
        """Send until accepted. Returns the values that came along."""
        values = {}
        for _ in range(_MAX_REFUSALS):
            is_accepted, new_values = self._link.send_once(packet)
            values.update(new_values)
            self._take_values(new_values)
            if is_accepted:
                return values
            time.sleep(0.002)
        raise ConnectionError("Endstufe nimmt nichts an")

    def _ask(self, address):
        return self._exchange(read_packet(address))

    def _read(self, addresses):
        """Ask until every address was answered. Answers often come one frame later."""
        values = {}
        missing = list(addresses)
        for _ in range(_READ_ROUNDS):
            for address in missing:
                values.update(self._ask(address))
                self._send_mutes_early()
                time.sleep(0.005)
            missing = [address for address in missing if address not in values]
            if not missing:
                return values
        raise ConnectionError(f"{len(missing)} Werte ohne Antwort")

    def _read_value(self, name):
        address = self._addresses[name]
        return _decode_number(address, self._read([address])[address])

    def _press(self, button):
        self._exchange(write_packet(button, PRESSED))
        time.sleep(1)
        self._exchange(write_packet(button, RELEASED))

    # ---------- Incoming values ----------

    def _take_values(self, values):
        """Every frame can hold anything, also what nobody asked for."""
        for operation, name in _LEVEL_NAMES.items():
            if (operation,) in values:
                self.readings[name] = _signed(values[(operation,)])
                if operation == Levels.OUTPUT:
                    self.store_readings()
        for address, data in values.items():
            if len(address) > 1:
                self._take_value(address, data)

    def _take_value(self, address, data):
        block, member, place, _ = address
        is_output = place in _OUTPUTS
        if address == STATUS:
            self._take_status(data)
        elif address == PRESET_NAME:
            self.preset = decode_text(data)
        elif address == DEVICE_NAME:
            self.name = decode_text(data)
        elif (block, member) == (Block.LIMITER, Member.THRESHOLD) and is_output:
            limits = self.readings.setdefault("limit", [None] * CHANNELS)
            limits[place - OUTPUT] = round(_decode_number(address, data), 3)
        elif block == Block.LOW_PASS and member in (Member.HZ, Member.ENABLED) and is_output:
            self._low_passes[(member, place)] = _decode_number(address, data)
            self.is_sub = [self._is_sub_output(output) for output in _OUTPUTS]
        elif self._is_set_up and address in self._names:
            self.current[self._names[address]] = _decode_number(address, data)

    def _is_sub_output(self, output):
        is_on = bool(self._low_passes.get((Member.ENABLED, output)))
        hz = self._low_passes.get((Member.HZ, output), 20000)
        return is_on and hz < _SUB_MAX_LOW_PASS_HZ

    def _take_status(self, data):
        in_standby = is_standby(data)
        if self.is_standby is not None and in_standby != self.is_standby:
            self._handle_standby_change(in_standby)
        self.is_standby = in_standby
        self.readings["schutz"] = is_protecting(data)

    # ---------- Setup ----------

    def _set_up(self):
        """After connecting or a preset change: find free input bands and read all values."""
        self._early_mutes = set()
        self._read([PRESET_NAME])
        if self.band_map and self._known_preset is not None:
            if self._keep_bands():
                return
            self.forget_values()
        addresses, current = self._recall_bands()
        if not current:
            self.set_free_bands(self._find_free_bands())
            addresses = self._list_addresses()
            current = self._read_current(addresses)
        with self.lock:
            self._addresses = addresses
            self._names = {address: name for name, address in addresses.items()}
            self.current = current
        self._known_preset = self.preset
        self._is_set_up = True
        self._finish_reading(is_first_of_preset=True)

    def _list_addresses(self):
        """{value name: address}"""
        addresses = _level_addresses()
        for place, bands in self.band_map.items():
            for index, band in enumerate(bands):
                for kind, member in _BAND_MEMBERS.items():
                    addresses[f"{kind}/{place}/{index}"] = (Block.EQ, member, place, band)
        return addresses

    def _recall_bands(self):
        """Returns (addresses, values) if the group EQ of the last run is still there."""
        self.band_map = self._remembered_bands() or {}
        if self.band_map:
            addresses = self._list_addresses()
            current = self._read_current(addresses)
            if self._adopt_remembered_eq(current):
                return addresses, current
            self.band_map = {}
        return {}, {}

    def _read_current(self, addresses):
        values = self._read(addresses.values())
        return {
            name: _decode_number(address, values[address]) for name, address in addresses.items()
        }

    def _keep_bands(self):
        """Same preset: keep the bands, otherwise the group EQ would be there twice."""
        current = self._read_current(self._addresses)
        if self.preset != self._known_preset and not self.was_only_renamed(current):
            return False
        with self.lock:
            self.current = current
            self._known_preset = self.preset
            self._is_set_up = True
        return True

    def _find_free_bands(self):
        """Bands that are off or have no effect, from the last to the first."""
        members = (Member.DB, Member.TYPE, Member.ENABLED)
        addresses = [
            (Block.EQ, member, place, band)
            for place in range(CHANNELS)
            for band in range(EQ_BANDS)
            for member in members
        ]
        values = self._read([*addresses, PRESET_NAME])

        def is_free(place, band):
            db, type_, is_on = (values[(Block.EQ, member, place, band)] for member in members)
            return not is_on[0] or (type_[0] == _PEAKING and db == b"\0\0")

        return {
            place: [band for band in range(EQ_BANDS - 1, -1, -1) if is_free(place, band)]
            for place in range(CHANNELS)
        }

    # ---------- Sending values ----------

    def _send_mutes_early(self):
        """Reading everything after connecting takes seconds, and a mute must not wait for that.
        It is checked and repeated afterwards like every other value."""
        if self._is_set_up or self.is_standby:
            return
        for name in _MUTES:
            is_missing = self.wanted.get(name) == 1 and self.confirmed.get(name) != 1
            if is_missing and name not in self._early_mutes:
                self._early_mutes.add(name)
                self._exchange(write_packet(self._addresses[name], MUTED))

    def _write(self, name):
        address = self._addresses[name]
        start = time.perf_counter()
        wanted = self.wanted[name]
        if name in _MUTES and not wanted:
            self._read([PRESET_NAME])
            if self.preset != self._known_preset:
                return  # It was meant for the outputs of the other preset
        format_, factor = VALUE_FORMATS[address[1]]
        self.take_unsent_mutes()  # The other one is sent in the next step
        if not self.start_sending(name, wanted):
            return
        self._exchange(write_packet(address, struct.pack(format_, int(round(wanted * factor)))))
        if name in _MUTES:
            self._ask(address)  # The first answer can still be from before
        while time.perf_counter() - start < _CONFIRMATION_S:
            values = self._ask(address)
            if address in values:
                self.current[name] = _decode_number(address, values[address])
                if self.is_same(name, self.current[name], wanted):
                    latency_ms = round((time.perf_counter() - start) * 1000)
                    self.note_proof({name})
                    self.store_result(name, wanted, True, latency_ms)
                    return
            if self.wanted[name] != wanted:
                return  # The slider has moved on, so send the newest value at once
        self.store_result(name, wanted, False, 0)

    def _handle_pending(self, name):
        if self.confirmed.get(name) != self.wanted.get(name):
            self._write(name)
            return
        # The value had arrived and is different now. Preset or standby can be the reason
        self._read([PRESET_NAME, STATUS])
        if self.preset != self._known_preset or self.is_standby:
            return
        seconds = self.seconds_since_power_on()
        is_starting = seconds is not None and seconds < POWER_ON_PHASE_S + _SETTLING_S
        if is_starting or not self.controller or self.controller.keeps_own_values:
            self._write(name)
            return
        for _ in range(2):  # The first answer can be out of date
            self.current[name] = self._read_value(name)
        if self.was_changed_outside(name) and not self._is_reached(name):
            self.adopt_outside_change(name)

    # ---------- Standby ----------

    def _handle_standby_change(self, in_standby):
        """Mutes do not survive standby reliably: remember them and set them again."""
        with self.lock:
            if in_standby:
                self.power_on_time = None
                # Switched at the amplifier: without the silent time it did not store the mutes
                self.has_stored_mutes = self.is_preparing_standby
                if not self.has_stored_mutes:
                    self.mutes_before_standby = {}
            else:
                self.power_on_time = time.perf_counter()
                self._has_restored_mutes = False
                # It may start with an older state, which is not a change by hand
                self.confirmed = {}
                self._attempts = {}
            for name in _MUTES:
                self._want_mute_again(name, forces_sending=not in_standby)
        if self.controller:
            text = "Standby" if in_standby else "eingeschaltet"
            self.controller.log(f"{self.display_name()}: {text}")

    def _want_mute_again(self, name, *, forces_sending):
        value = self.wanted_or_current(name)
        if value is None:
            return
        self.initial.setdefault(name, value)
        self.send_again(name, value)
        if forces_sending and value:
            self.current[name] = None

    def _restore_mutes(self):
        """Now the IPD takes mutes. Bring back the state from before standby."""
        with self.lock:
            self._attempts = {}
            self.confirmed = {}
            for name, value in (self.mutes_before_standby or self.mutes_before_job or {}).items():
                self.send_again(name, value)
            self.mutes_before_standby = {}
            self.mutes_before_job = None
            self._has_restored_mutes = True

    def _are_mutes_wanted(self):
        return all(self.wanted.get(name) == 1 for name in _MUTES)

    def _prepare_standby(self):
        """Mute, leave the connection alone, then standby. Otherwise the IPD would start with an
        older state and be open for about 2 s."""
        if self.is_standby:
            return
        with self.lock:
            self.mute_watch.start()
            mutes_before = {name: self.wanted_or_current(name) for name in _MUTES}
            for name in _MUTES:
                self.initial.setdefault(name, self.current[name])
                self.send_again(name, 1)
            silence = _SILENCE_BEFORE_STANDBY_S + 2
            self.standby_ready_time = time.perf_counter() + silence
        reason = _CANCELLED
        try:
            reason = self._enter_standby(mutes_before)
        except Exception:
            reason = "Verbindung verloren"
            raise
        finally:
            self._finish_standby(mutes_before, reason)

    def _enter_standby(self, mutes_before):
        """Returns why it did not work (German), or ''."""
        if not self._confirm_mutes():
            return "Mute wurde nicht angenommen"
        self._link.close()
        if not self._stay_silent():
            return _CANCELLED
        addresses = [self._addresses[name] for name in _MUTES]
        values = self._read([*addresses, PRESET_NAME])
        if self.preset != self._known_preset:
            return "inzwischen wurde ein anderes Preset geladen"
        if any(_decode_number(address, values[address]) != 1 for address in addresses):
            return "Ausgang ist nicht mehr stumm"
        if self.command or not self._are_mutes_wanted():
            return _CANCELLED
        with self.lock:
            self.mutes_before_standby = self.mute_watch.apply(mutes_before)
        self._switch_to_standby()
        return "" if self.is_standby else "die IPD ist nicht in Standby gegangen"

    def _confirm_mutes(self):
        for name in _MUTES:
            for _ in range(5):
                self.current[name] = self._read_value(name)
                if self.current[name] == 1:
                    break
                self._write(name)
        return all(self.current[name] == 1 for name in _MUTES)

    def _stay_silent(self):
        """Returns False if the user changed his mind meanwhile."""
        self.standby_ready_time = time.perf_counter() + _SILENCE_BEFORE_STANDBY_S
        while time.perf_counter() < self.standby_ready_time:
            if self.command or self.is_ended or not self._are_mutes_wanted():
                return False
            time.sleep(0.1)
        return True

    def _switch_to_standby(self):
        """Sometimes the IPD goes to standby without an answer, so connect again and look."""
        for attempt in range(1, _STANDBY_ATTEMPTS + 1):
            is_first = attempt == 1
            try:
                if is_first:
                    self._press(STANDBY)
                end = time.perf_counter() + (5 if is_first else 1)
                while not self.is_standby and time.perf_counter() < end:
                    self._ask(STATUS)
                return
            except OSError:
                if attempt == _STANDBY_ATTEMPTS:
                    raise
                self._link.close()
                time.sleep(1)

    def _finish_standby(self, mutes_before, reason):
        if self.command == POWER_ON_COMMAND:  # Meant "cancel", the IPD is still on
            self.command = None
        with self.lock:
            if reason:
                self.mutes_before_standby = {}
                for name, value in self.mute_watch.apply(mutes_before).items():
                    if self.wanted.get(name) == 1:  # Otherwise changed by hand meanwhile
                        self.send_again(name, value)
            self.mute_watch.stop()
            self.standby_ready_time = None
        self.standby_fault = ""
        if reason and reason != _CANCELLED:
            self.standby_fault = "Standby nicht ausgeführt: " + reason
        if reason and self.controller:
            self.controller.log(f"{self.display_name()}: Standby nicht ausgeführt, {reason}")

    # ---------- Loop ----------

    def _check_mutes_after_power_on(self):
        """An IPD can open its outputs a while after power-on in spite of the mutes."""
        self.power_on_time = None
        with self.lock:
            for name in _MUTES:
                if self.wanted.get(name):
                    self.current[name] = None  # Sends the mute once more, to be sure
                    self.send_again(name, self.wanted[name])

    def _poll(self):
        """Ask for one value. Every frame brings the levels, too."""
        self._poll_count += 1
        count = self._poll_count
        seconds = self.seconds_since_power_on()
        if seconds is not None and seconds < MAYBE_OPEN_S and count % 10 == 0:
            name = _MUTES[count // 10 % len(_MUTES)]
            self.current[name] = self._read_value(name)
        elif seconds is not None and seconds >= MAYBE_OPEN_S:
            self._check_mutes_after_power_on()
        elif count % 8 == 0:
            addresses = list(self._addresses.values())
            for address, data in self._ask(addresses[count // 8 % len(addresses)]).items():
                if address in self._names:
                    self.current[self._names[address]] = _decode_number(address, data)
        else:
            self._ask(_REGULAR_QUESTIONS[count // 5 % len(_REGULAR_QUESTIONS)])

    def _do_step(self):
        if not self._is_set_up:
            self._set_up()
            self.insist_on_quiet_values()
        if self.preset != self._known_preset:
            self._is_set_up = False
            return
        command, self.command = self.command, None
        if command == STANDBY_COMMAND:
            self._prepare_standby()
            return
        if command == POWER_ON_COMMAND:
            self._press(POWER_ON)
        seconds = self.seconds_since_power_on()
        if seconds is not None and seconds >= POWER_ON_PHASE_S and not self._has_restored_mutes:
            self._restore_mutes()
        pending = self.pending_names()
        if pending:
            self._handle_pending(pending[0])
            return
        self._poll()
        time.sleep(0.01)

    def _handle_fault(self, error):
        self.fault = str(error) or type(error).__name__
        if "timed out" in self.fault or NOT_CONNECTED in self.fault:
            self.fault += (
                " - ist die IPD schon mit einem anderen Programm verbunden (z. B. IntelliDrive)?"
            )
        self._link.close()
        self._is_set_up = False
        self.note_interruption()
        time.sleep(1)

    def run(self):
        """Until is_ended is set."""
        while not self.is_ended:
            if self.is_borrowed:  # The IPD takes only one connection
                self._link.close()
                self.released.set()
                time.sleep(0.05)
                continue
            try:
                self._do_step()
            except Exception as error:  # noqa: BLE001  the loop must go on whatever happens
                self._handle_fault(error)
        self._link.close()
        self.released.set()
