# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Simulated amplifiers for t_random.py, and what each of them has to do."""

import random
import struct

from sample_presets import cvr_settings, ipd_settings
from simulators import CvrSimulator, IpdSimulator
from virtual_network import VirtualNetwork

from ampcontrol.formats import cvr, ipd
from ampcontrol.protocol.cvr.observer import ObservedCvr
from ampcontrol.protocol.cvr.packets import build_load_slot, build_save_slot
from ampcontrol.protocol.ipd.observer import ObservedIpd

CVR_BLOCK = 515
CVR_VOLUME, CVR_OPEN, CVR_BYPASS, CVR_BANDS = 36 + 369, 36 + 48, 36 + 225, 36 + 85 + 14
CVR_NAME = slice(2160, 2192)
IPD_LOAD = (11, 26, 0, 1)
IPD_SLOT = (9, 18, 0, 0)
TOLERANCE = 0.06


class Crash(BaseException):
    """The program ends at this very moment. Not an Exception, so nobody in it can catch it."""


# ---------- Network ----------


class RandomNetwork(VirtualNetwork):
    """Loses and delays packets, and amplifiers can be missing."""

    def __init__(self, benches):
        self.benches = {bench.ip: bench for bench in benches}
        cvrs = {bench.ip: bench for bench in benches if bench.type == "CVR"}
        super().__init__(cvrs, {bench.ip: bench for bench in benches if bench.type == "IPD"})
        self.random = random.Random(0)
        self.loss = self.lateness = 0.0
        self.is_crashed = False
        self.packets = 0
        self._late = {}
        for bench in benches:
            bench.network = self

    def record(self, kind, address, content=b""):
        """Only counts, because a list of all packets would get too long."""
        if self.is_crashed:
            raise Crash
        self.packets += kind == "send"

    def is_lost(self):
        return self.random.random() < self.loss

    def cvr_answers(self, ip, data):
        bench = self.benches.get(ip)
        if not bench or bench.is_missing or self.is_lost():
            return []
        answers = bench.handle(data)
        if self.random.random() < self.loss / 3:  # One part is enough to spoil a long answer
            answers = answers[1:]
        late = self._late.pop(ip, [])
        if answers and self.random.random() < self.lateness:
            self._late[ip] = answers
            return late
        return [*late, *answers]


# ---------- One amplifier ----------


class Bench:
    """A simulated amplifier and what is expected from it."""

    type = ""
    outputs = 0

    def __init__(self, ip, simulator):
        self.ip = ip
        self.id = f"{self.type} {ip}"
        self.simulator = simulator
        self.network = None
        self.amp = None  # Of the running program
        self.is_missing = False
        self.job = None  # Name of a job that may open outputs for a moment
        self.is_sending_preset = False
        self.ignores_moments = False
        self.faults = []
        self.writes = 0
        self.may_open = self.opened()
        self.preset_count = 0
        self.epoch = 0  # Counts everything after which old undo steps are void
        self.changed_at = {}  # {value name: time of the last change by hand}
        self.band_changed_at = 0.0
        self.eq = dict.fromkeys(range(self.outputs), "ok")
        """{input: state}. "missing" after another preset, "foreign" after a change by hand,
        "older" if the program ended before it could send the last change."""
        self.at_lowest = set()  # Levels changed by hand when the group could not go lower
        self.muted_at = {}  # {value name: time of the last mute or opening by hand}
        self.eq_places = set()  # Bands that were used for the group EQ
        self.touched = set()  # Values that the program changed
        self.is_unclear = False  # The expectations are set again at the next rest
        self.values = self.read_values()
        self.bands = self.read_bands()

    def watch(self, work):
        """Run something that the program sent, and check what it changed."""
        before, levels = self.opened(), self.levels()
        result = work()
        if self.job:
            return result
        for channel, (old, new) in enumerate(zip(before, self.opened())):
            if new and not old and not self.may_open[channel]:
                is_corrected_soon = self.amp.wanted.get(f"mute/{channel}") == 1
                if not (is_corrected_soon and self.ignores_moments):
                    self.faults.append(f"{self.id} output {channel} was opened by the program")
        for channel, (old, new) in enumerate(zip(levels, self.levels())):
            wanted = self.amp.wanted.get(f"gain/{channel}")
            if self.is_sending_preset:
                continue
            if new > old + TOLERANCE and (wanted is None or abs(new - wanted) > TOLERANCE):
                self.faults.append(f"{self.id} level {channel} rose from {old:g} to {new:g}")
        return result

    def rebase(self):
        """What is in the amplifier now is the new starting point."""
        self.epoch += 1
        self.preset_count += 1
        self.values = self.read_values()
        self.bands = self.read_bands()
        self.eq_places = set()
        self.changed_at = {}
        self.at_lowest = set()

    def accept_as_it_is(self):
        """After an action that failed halfway. Only what the program set itself is known."""
        self.is_unclear = False
        self.rebase()
        self.values.update(dict.fromkeys(set(self.amp.initial) & set(self.values)))
        for place, band in self.bands.items():
            if self.own_band_name(*place) in self.amp.wanted:
                self.eq_places.add(place)
                self.bands[place] = {**band, "db": 0.0}

    def forget_overtaken(self, known):
        """The user set a value before the program knew that somebody had changed it."""
        for name in self.changed_at:
            if name in self.values and name not in known and name in self.amp.initial:
                self.values[name] = None

    def is_noticed(self):
        """Whether the program knows which preset is loaded."""
        preset = self.amp.preset
        return bool(self.amp.current) and self.reported_name() in (preset, "(M)" + preset)

    def has_unread_values(self, kind=""):
        """The amplifier has changed, by hand or by a command, and the program does not know."""
        actual = self.expected()
        return any(
            name.startswith(kind)
            and name in actual
            and not self.amp.is_same(name, value, actual[name])
            for name, value in self.amp.current.items()
            if (self.changed_at.get(name) or self.network.loss) and value is not None
        )

    def is_sending(self):
        """Also if the amplifier gets the values only after standby."""
        amp = self.amp
        return any(
            not amp.is_same(name, amp.current.get(name), value)
            for name, value in amp.wanted.items()
        )

    def says_eq_differs(self):
        """One of both notices is on the page, with the button to send the EQ again."""
        return self.amp.needs_group_eq or self.amp.is_eq_changed_outside

    def follow_untouched(self):
        """What the program never changed can only be changed by somebody else."""
        for name, value in self.read_values().items():
            if name not in self.amp.initial:
                self.values[name] = value
            elif name not in self.touched and (name in self.changed_at or "mute" in name):
                old = self.values[name]
                if old is not None and abs(old - self.amp.initial[name]) > TOLERANCE:
                    self.values[name] = None  # The program did not know of the change yet
        self.touched = set(self.amp.initial)
        names = {place: self.own_band_name(*place) for place in self.bands}
        self.eq_places |= {place for place, name in names.items() if name in self.amp.wanted}

    def known_values(self):
        """{name: wanted value}, without those somebody changed and the program did not notice."""
        amp, actual = self.amp, self.expected()
        if not self.is_noticed():
            return {}
        values = {}
        for name, current in amp.current.items():
            if name in amp.wanted:
                is_adopted = amp.confirmed.get(name) != amp.wanted[name] or amp.is_same(
                    name, current, amp.wanted[name]
                )
                is_changed = name in self.changed_at and not amp.is_same(
                    name, current, actual.get(name, current)
                )
                if is_adopted and not is_changed:
                    values[name] = amp.wanted[name]
            elif name in actual and amp.is_same(name, current, actual[name]):
                values[name] = current
        return values

    def foreign_bands(self):
        """{(input, band): values} that do not belong to the preset."""
        return {
            place: band
            for place, band in self.read_bands().items()
            if not self.is_same_band(band, self.bands[place])
        }

    @staticmethod
    def is_same_band(a, b):
        """Without level only the level counts."""
        is_flat = abs(a["db"]) < 0.01 and abs(b["db"]) < 0.01
        return is_flat or (
            abs(a["db"] - b["db"]) < TOLERANCE
            and abs(a["hz"] - b["hz"]) <= 0.6
            and abs(a["q"] - b["q"]) < TOLERANCE
        )

    def own_band_name(self, place, band):
        bands = self.amp.band_map.get(place, [])
        return f"eqdb/{place}/{bands.index(band)}" if band in bands else None


class CvrBench(Bench):
    type = "CVR"
    outputs = 4
    new_amp = ObservedCvr

    def __init__(self, ip, seed):
        rng = random.Random(seed)
        simulator = CvrSimulator(cvr_settings(), 0, name=f"Rack {ip[-1]}")
        for slot in (7, 6, 5):
            simulator.settings = _random_cvr_preset(rng, slot)
            simulator.handle(build_save_slot(slot, f"Preset {slot}".encode()))
        simulator.handle(build_load_slot(5))
        super().__init__(ip, simulator)
        self._boot = bytes(simulator.settings)

    def handle(self, data):
        if len(data) > 10 and data[12] == 1:
            self.writes += 1
            self.faults += _forbidden(data)
            return self.watch(lambda: self.simulator.handle(data))
        return self.simulator.handle(data)

    def _read(self, format_, offset, channel):
        return struct.unpack_from(format_, self.simulator.settings, offset + CVR_BLOCK * channel)[0]

    def opened(self):
        return [bool(self._read("B", CVR_OPEN, channel)) for channel in range(4)]

    def levels(self):
        return [self._read("<f", CVR_VOLUME, channel) for channel in range(4)]

    def read_values(self):
        values = {f"gain/{channel}": level for channel, level in enumerate(self.levels())}
        values.update({f"mute/{c}": int(not is_open) for c, is_open in enumerate(self.opened())})
        bypasses = {f"einaus/{c}": int(bool(self._read("B", CVR_BYPASS, c))) for c in range(4)}
        return {**values, **bypasses}

    def read_bands(self):
        bands = {}
        for channel in range(4):
            for band in range(8):
                offset = CVR_BANDS + 14 * band
                code, db, hz, q = (
                    self._read(format_, offset + shift, channel)
                    for format_, shift in (("b", 0), ("<f", 1), ("<f", 5), ("<f", 9))
                )
                is_on = code >= 0
                bands[(channel, band + 1)] = {"db": db if is_on else 0.0, "hz": hz, "q": q}
        return bands

    def write_by_hand(self, name, value):
        kind, channel = name.split("/")[:2]
        channel = int(channel)
        settings = self.simulator.settings
        position = CVR_BLOCK * channel
        if kind == "gain":
            struct.pack_into("<f", settings, CVR_VOLUME + position, value)
        elif kind == "mute":
            settings[CVR_OPEN + position] = int(not value)
        else:
            settings[CVR_BYPASS + position] = value
        self._mark_modified()

    def write_band(self, place, db):
        channel, band = place
        offset = CVR_BANDS + CVR_BLOCK * channel + 14 * (band - 1)
        self.simulator.settings[offset] = 0
        struct.pack_into("<f", self.simulator.settings, offset + 1, db)
        self._mark_modified()

    def _mark_modified(self):
        name = bytes(self.simulator.settings[CVR_NAME])
        if not name.startswith(b"(M)"):
            self.simulator.settings[CVR_NAME] = (b"(M)" + name)[:32]

    def is_loaded(self, slot):
        return f"#{5 + slot % 3:02d}." in self.reported_name()

    def load_by_hand(self, slot):
        self.simulator.handle(build_load_slot(5 + slot % 3))

    def restart(self):
        self.simulator.settings = bytearray(self._boot)
        self.simulator.is_standby = 0

    def remember_boot(self):
        self._boot = bytes(self.simulator.settings)

    def reported_name(self):
        return cvr.read_reported_name(self.simulator.settings) or "-"

    def expected(self):
        """All values as the page must show them."""
        is_known = bool(self.amp.band_map)
        return self.amp._read_values(bytes(self.simulator.settings)) if is_known else {}


def _random_cvr_preset(rng, slot):
    preset = cvr.read_preset(cvr_settings(), f"Preset {slot}")
    for channel in preset["kanaele"]:
        channel["offen"] = rng.random() < 0.7
        for index in range(rng.randrange(4)):
            hz, db = rng.choice((80, 300, 1200, 5000)), rng.choice((-6.0, -2.5, 3.0))
            channel["ein"]["eq"][index].update(an=True, typ="Glocke", hz=hz, db=db, q=2.0)
    settings = bytearray(cvr.write_preset(preset)[: cvr.SYNC_SIZE])
    for channel in range(4):
        level = rng.choice((0.0, -3.0, -6.5, -20.0))
        struct.pack_into("<f", settings, CVR_VOLUME + CVR_BLOCK * channel, level)
    return settings


def _forbidden(packet):
    """No part count of 0, and never "delete all"."""
    message = packet[10:]
    is_delete_all = message[1] == 0x3B and message[10] >= 3
    return ["forbidden packet " + packet.hex()] if packet[4] < 1 or is_delete_all else []


_IPD_BANDS = {
    (place, band): {
        "db": (5, 0, place, band),
        "hz": (5, 1, place, band),
        "q": (5, 2, place, band),
        "on": (5, 24, place, band),
    }
    for place in range(2)
    for band in range(10)
}


class IpdBench(Bench):
    type = "IPD"
    outputs = 2
    new_amp = ObservedIpd
    MUTES = ((7, 14, 128, 0), (7, 14, 129, 0))
    GAINS = ((0, 0, 128, 0), (0, 0, 129, 0))
    LINKS = ((10, 25, 0, 2), (10, 25, 128, 2))

    def __init__(self, ip, seed):
        rng = random.Random(seed)
        settings = {**ipd_settings(), **dict.fromkeys(self.LINKS, b"\0")}
        simulator = IpdSimulator(settings, 0)
        for slot in (8, 7):
            for address in self.MUTES:
                simulator.settings[address] = bytes([rng.random() < 0.3])
            for address in self.GAINS:
                simulator.settings[address] = struct.pack(">h", -100 * rng.randrange(20))
            simulator.write(IPD_SLOT, struct.pack(">L", slot))
            simulator.write((9, 16, 0, 0), f"Preset {slot}".encode().ljust(16))
            simulator.write((11, 26, 0, 2), b"\1")
        self._refusing = IpdSimulator(settings, 1)
        super().__init__(ip, simulator)
        self._boot = dict(simulator.settings)

    def connect(self):
        accept, refuse = self.simulator.connect(), self._refusing.connect()

        def handle(data):
            if self.is_missing:
                return b""
            if self.network.is_lost():
                return refuse(data)
            return self.watch(lambda: accept(data))

        return handle

    def watch(self, work):
        before, was_standby = dict(self.simulator.settings), self.simulator.is_standby
        result = super().watch(work)
        self.writes += self.simulator.settings != before
        self.epoch += self.simulator.is_standby != was_standby
        return result

    def opened(self):
        return [self.simulator.settings[address] == b"\0" for address in self.MUTES]

    def levels(self):
        return [struct.unpack(">h", self.simulator.settings[a])[0] / 100 for a in self.GAINS]

    def read_values(self):
        values = {f"gain/{channel}": level for channel, level in enumerate(self.levels())}
        values.update({f"mute/{c}": int(not is_open) for c, is_open in enumerate(self.opened())})
        return values

    def read_bands(self):
        bands = {}
        for (place, band), names in _IPD_BANDS.items():
            read = self.simulator.settings
            db = struct.unpack(">h", read[names["db"]])[0] / 100
            is_on = read[names["on"]] == b"\1"
            bands[(place, band)] = {
                "db": db if is_on else 0.0,
                "hz": ipd.decode_value(names["hz"], read[names["hz"]]),
                "q": ipd.decode_value(names["q"], read[names["q"]]),
            }
        return bands

    def write_by_hand(self, name, value):
        kind, channel = name.split("/")[:2]
        if kind == "gain":
            self.simulator.settings[self.GAINS[int(channel)]] = struct.pack(
                ">h", round(value * 100)
            )
        elif kind == "mute":
            self.simulator.settings[self.MUTES[int(channel)]] = bytes([value])

    def write_band(self, place, db):
        names = _IPD_BANDS[place]
        self.simulator.settings[names["db"]] = struct.pack(">h", round(db * 100))
        self.simulator.settings[names["on"]] = b"\1"

    def load_by_hand(self, slot):
        self.simulator.write(IPD_SLOT, struct.pack(">L", 7 + slot % 2))
        self.simulator.write(IPD_LOAD, b"\1")

    def is_noticed(self):
        # The observer shows the new name a moment before it reads the new values
        return super().is_noticed() and self.amp._known_preset == self.amp.preset

    def is_loaded(self, slot):
        """The IPD does not tell when the same preset is loaded again."""
        return self.reported_name() == f"Preset {7 + slot % 2}"

    def restart(self):
        self.simulator.settings = dict(self._boot)
        self.simulator.is_standby = False

    def remember_boot(self):
        self._boot = dict(self.simulator.settings)

    def reported_name(self):
        return self.simulator.preset_name.decode().strip()

    def expected(self):
        settings = self.simulator.settings
        return {
            name: ipd.decode_value(address, settings[address])
            for name, address in self.amp._addresses.items()
        }
