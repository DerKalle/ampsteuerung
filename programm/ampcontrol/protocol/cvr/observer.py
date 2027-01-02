# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Watches all CVRs in one thread over the shared connection."""

import contextlib
import struct
import time

from ...errors import UserError
from ...formats import cvr
from ..mute_watch import is_mute
from ..observed_amp import UNKNOWN, ObservedAmp
from .packets import Function, build_setting
from .readings import MIN_READINGS_SIZE, decode_identity, decode_readings

_MISSING_PAUSE_S = 3
"""A missing amplifier is only asked now and then, otherwise it would slow down the others."""
_FAULT_PAUSE_S = 1
_SETTINGS_INTERVAL_S = 1.0
_MAX_VALUES_PER_ROUND = 12
_PACKET_PAUSE_S = 0.003
_MUTE_PAUSE_S = 0.001
"""The next mute mostly goes to another amplifier, so this can be shorter."""
_MUTE_REPETITIONS = 2
_SUB_MAX_LOW_PASS_HZ = 400
_SILENT_SOURCE_DB = -60
_FLAT_DB = 0.05
_PLAIN_TYPES = (0, 1, 2)  # Peaking and shelves: without level they have no effect

_FIELDS = {"gain": "volume", "mute": "open", "einaus": "in_bypass"}
_BAND_FIELDS = {"eqdb": "db", "eqhz": "hz", "eqq": "q", "eqtyp": "type"}


def _is_free(band):
    """Not used by the preset: never switched on, or without effect."""
    is_flat_peaking = band.code == 0 and band.db == 0
    return band.reset == 0 and (band.code == -1 or is_flat_peaking)


def _read_routing(data, channel):
    """Inputs feeding an output, with their gain without EQ, as sent to the page."""
    gain = sum(cvr.read_raw(data, field, channel) for field in ("gain", "trim", "volume"))
    sources = []
    for source in range(cvr.INPUTS):
        db, is_on = cvr.read_raw(data, f"mix{source}", channel)
        if is_on and db > _SILENT_SOURCE_DB:
            sources.append([source, round(db + gain, 2), round(db, 2)])
    low_pass = cvr.read_raw_filters(data, "out", channel)[cvr.LOW_PASS]
    return {"q": sources, "sub": low_pass.is_on and low_pass.hz < _SUB_MAX_LOW_PASS_HZ}


class ObservedCvr(ObservedAmp):
    amp_type = "CVR"
    channel_count = cvr.CHANNELS
    RANGES = {
        "gain": (-80, 0, 1),
        "mute": (0, 1, 0),
        "eqdb": (-12, 12, 1),
        "eqhz": (20, 20000, 0),
        "eqq": (0.4, 25, 1),
        "eqtyp": (-11, 10, 0),
        "einaus": (0, 1, 0),  # 1: the EQ of this input is bypassed
    }

    def __init__(self, ip):
        super().__init__(ip)
        self.next_round_time = 0.0
        self._settings_time = 0  # 0: settings have to be read

    @property
    def is_ready(self):
        return self._settings_time > 0

    def _require_reading(self):
        self._settings_time = 0

    def is_same(self, name, a, b):
        """The CVR calculates with 32 bit floats, so compare exactly these."""
        return a is not None and struct.pack("<f", a) == struct.pack("<f", b)

    def _build_packet(self, name, value):
        kind, channel, *band = name.split("/")
        if band:
            number = self.band_map[int(channel)][int(band[0])]
            field = f"in{number}_{_BAND_FIELDS[kind]}"
        else:
            field = _FIELDS[kind]
        if kind == "mute":
            value = 1 - value  # The CVR stores "open"
        is_float = cvr.FIELDS[field].format == "<f"
        return build_setting(field, int(channel), value if is_float else int(value))

    def build_mute(self, name):
        return self._build_packet(name, 1)

    # ---------- Settings ----------

    def _read_values(self, data):
        values = {}
        for channel in range(cvr.CHANNELS):
            values[f"gain/{channel}"] = cvr.read_raw(data, "volume", channel)
            values[f"mute/{channel}"] = 1 - cvr.read_raw(data, "open", channel)
            values[f"einaus/{channel}"] = int(bool(cvr.read_raw(data, "in_bypass", channel)))
            bands = cvr.read_raw_filters(data, "in", channel)
            for index, number in enumerate(self.band_map[channel]):
                band = bands[number]
                place = f"{channel}/{index}"
                values[f"eqdb/{place}"] = band.db
                values[f"eqhz/{place}"] = band.hz
                values[f"eqq/{place}"] = band.q
                values[f"eqtyp/{place}"] = band.code
        return values

    def _adopt_preset(self, data):
        """Find out whether another preset was loaded. "(M)" only means that it was modified."""
        name = cvr.read_reported_name(data) or "-"
        is_other_name = name not in (self.preset, "(M)" + self.preset)
        self.preset = name
        if self.band_map and is_other_name and not self.was_only_renamed(self._read_values(data)):
            self.forget_values()
            self.band_map = {}
        if not self.band_map and not self._recall_bands(data):
            self.set_free_bands({c: self._find_free_bands(data, c) for c in range(cvr.CHANNELS)})

    def _recall_bands(self, data):
        self.band_map = self._remembered_bands() or {}
        if self.band_map and not self._adopt_remembered_eq(self._read_values(data)):
            self.band_map = {}
        return bool(self.band_map)

    @staticmethod
    def _find_free_bands(data, channel):
        """From the last to the first, because presets use the first ones."""
        bands = cvr.read_raw_filters(data, "in", channel)
        return [number for number in range(cvr.EQ_BANDS, 0, -1) if _is_free(bands[number])]

    def _find_bypassed_bands(self, data, channel):
        """Filters of the preset that would start to work if the input EQ was switched on."""
        own_bands = self.band_map.get(channel, [])
        result = []
        for number, band in enumerate(cvr.read_raw_filters(data, "in", channel)):
            is_crossover = number in (cvr.HIGH_PASS, cvr.LOW_PASS)
            has_effect = is_crossover or band.code not in _PLAIN_TYPES or abs(band.db) >= _FLAT_DB
            is_own = (
                number in own_bands and f"eqdb/{channel}/{own_bands.index(number)}" in self.wanted
            )
            if band.is_on and has_effect and not is_own:
                name = {cvr.HIGH_PASS: "Hochpass", cvr.LOW_PASS: "Tiefpass"}.get(number, "")
                result.append({"hz": round(band.hz, 1), "db": round(band.db, 1), "art": name})
        return result

    def _update_bypassed_inputs(self, data, routing):
        """The group EQ has no effect at an input whose EQ is bypassed."""
        used = {source[0] for output in routing for source in output["q"]}
        bypassed = [
            channel
            for channel in range(cvr.CHANNELS)
            if channel in used and cvr.read_raw(data, "in_bypass", channel)
        ]
        self.input_eq_hint = ""
        if bypassed:
            numbers = ", ".join(str(channel + 1) for channel in bypassed)
            self.input_eq_hint = f"Eingangs-EQ aus (Eingang {numbers}), Gruppen-EQ wirkt dort nicht"
        self.readings["ein_aus"] = [
            self._find_bypassed_bands(data, channel) if channel in bypassed else None
            for channel in range(cvr.CHANNELS)
        ]

    def _update_setting_readings(self, data):
        def read_all(field):
            return [cvr.read_raw(data, field, channel) for channel in range(cvr.CHANNELS)]

        self.readings.update(
            limit=[round(volts, 2) for volts in read_all("rms_v")],
            peak=[round(volts, 2) for volts in read_all("peak_v")],
            rms_ms=read_all("rms_attack"),
            amp_gain=[round(gain, 1) for gain in read_all("gain")],
            kanalname=[cvr.decode_text(name) for name in read_all("name")],
        )

    def _read_settings(self, connection):
        """Without an answer everything stays as it was."""
        sent_names = self.sent_names()
        answer = connection.request(self.ip, Function.ALL_SETTINGS, wait=0.6, attempts=2)
        if not answer or len(answer.content) < cvr.SYNC_SIZE:
            return
        data = answer.content
        self._adopt_preset(data)
        is_first_of_preset = not self.current
        with self.lock:
            self.current = self._read_values(data)
            self.note_proof(sent_names)
        self.is_standby = bool(data[cvr.STANDBY_OFFSET])
        self.insist_on_quiet_values()
        routing = [_read_routing(data, channel) for channel in range(cvr.CHANNELS)]
        self._update_bypassed_inputs(data, routing)
        self._update_setting_readings(data)
        self.readings["weg"] = routing
        self.is_sub = [output["sub"] for output in routing]
        self._settings_time = time.perf_counter()
        self._finish_reading(is_first_of_preset=is_first_of_preset)

    # ---------- One round ----------

    def _identify(self, connection):
        """Returns False if the amplifier does not answer."""
        answer = connection.request(self.ip, Function.IDENTITY, wait=0.3, attempts=1)
        if not answer:
            self.fault = "keine Antwort"
            self.next_round_time = time.perf_counter() + _MISSING_PAUSE_S
            return False
        self.name = decode_identity(answer.content) or UNKNOWN
        self._require_reading()
        self._read_settings(connection)
        return True

    def _update_readings(self, connection):
        """Returns False if the amplifier does not answer."""
        answer = connection.request(self.ip, Function.READINGS, wait=0.25, attempts=2)
        if not answer or len(answer.content) < MIN_READINGS_SIZE:
            self.fault = "keine Antwort"
            if time.perf_counter() - self.last_seen > _MISSING_PAUSE_S:
                self.note_interruption()
                self.known_name = self.name
                self.name = UNKNOWN
                self.next_round_time = time.perf_counter() + _MISSING_PAUSE_S
            return False
        readings = decode_readings(answer.content)
        self.readings.update(
            ein=readings["eingang_v"],
            aus=readings["ausgang_v"],
            strom=readings["ausgang_a"],
            red=readings["begrenzung_db"],
            temp=readings["temperatur_c"],
            zustand=readings["zustand"],
            stoerung=readings["stoerung"],
            clip=readings["eingang_clip"],
        )
        self.store_readings()
        return True

    def _read_regularly(self, connection):
        """If the answer is lost, the next one is soon enough. The readings must not wait."""
        self._read_settings(connection)
        self._settings_time = time.perf_counter()

    def _send(self, names, connection):
        """Send wanted values, then read all settings back."""
        start = time.perf_counter()
        self.take_unsent_mutes()  # They are part of `names`, mutes come first
        values = {name: self.wanted[name] for name in names}
        if any(is_mute(name) and not value for name, value in values.items()):
            # Another preset can have been loaded a moment ago. Then the wishes are forgotten here,
            # and the loop below sends nothing
            self._read_regularly(connection)
        for name, value in values.items():
            if self.is_borrowed:
                return
            if not self.start_sending(name, value):
                continue  # Somebody has just decided otherwise, an output must not open now
            connection.send(self.ip, self._build_packet(name, value))
            time.sleep(_PACKET_PAUSE_S)
        time.sleep(0.01)
        self._read_regularly(connection)
        latency_ms = round((time.perf_counter() - start) * 1000)
        for name, value in values.items():
            if self.wanted.get(name) == value:  # Otherwise the slider has moved on
                has_arrived = self.is_same(name, self.current.get(name), value)
                self.store_result(name, value, has_arrived, latency_ms)

    def do_round(self, connection):
        if self.name == UNKNOWN and not self._identify(connection):
            return
        if not self._update_readings(connection):
            return
        if not self.is_ready:  # Start, or after a job of the setup
            self._read_settings(connection)
            return
        pending = self.pending_names()
        # First find all, because adopting one can change what is wanted from the others
        changed_outside = [name for name in pending if self.was_changed_outside(name)]
        for name in changed_outside:
            self.adopt_outside_change(name)
            pending.remove(name)
        if pending:
            self._send(pending[:_MAX_VALUES_PER_ROUND], connection)
        elif time.perf_counter() - self._settings_time > _SETTINGS_INTERVAL_S:
            self._read_regularly(connection)


def _send_new_mutes(amps, connection):
    """Muting must not wait until every amplifier has had its turn. So all amplifiers get their
    mutes at once and twice. The normal rounds send them again until they were read back."""
    mutes = [(amp, name) for amp in amps if amp.last_seen for name in amp.take_unsent_mutes()]
    mutes.sort(key=lambda mute: mute[1])  # One output of each amplifier after the other
    for _ in range(_MUTE_REPETITIONS):
        for amp, name in mutes:
            if amp.wanted.get(name) != 1 or amp.is_borrowed:
                continue
            with contextlib.suppress(UserError):  # No network. The round of the amplifier tells it
                connection.send(amp.ip, amp.build_mute(name))
            time.sleep(_MUTE_PAUSE_S)


def _observe_safely(amp, connection):
    """The loop must go on whatever happens. Faults are shown to the user."""
    if amp.is_borrowed:
        amp.released.set()
        return
    if time.perf_counter() < amp.next_round_time:
        return
    try:
        amp.do_round(connection)
    except Exception as error:  # noqa: BLE001
        amp.fault = str(error) or type(error).__name__
        amp.next_round_time = time.perf_counter() + _FAULT_PAUSE_S


def observe_cvrs(get_amps, connect, stop_event):
    """get_amps() returns the current list, connect() the shared connection."""
    while not stop_event.is_set():
        try:
            connection = connect()
        except UserError as error:
            for amp in get_amps():
                amp.fault = str(error)
            stop_event.wait(2)
            continue
        amps = get_amps()
        for amp in amps:
            _send_new_mutes(amps, connection)
            _observe_safely(amp, connection)
        time.sleep(0.02)
