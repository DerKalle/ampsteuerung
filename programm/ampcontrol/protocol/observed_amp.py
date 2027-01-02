# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""An amplifier that is watched all the time: what it reports, and what is wanted from it.

Values have names like "gain/0", "mute/1" (channel) or "eqdb/0/3" (input, band of the group EQ).
The page knows them, too. The observers send every wanted value until it was read back.
"""

import contextlib
import threading
import time

from ..errors import NothingChangedError
from ..limits import GROUP_EQ_BANDS
from .mute_watch import MuteWatch, is_mute, mute_name
from .statistics import Statistics

UNKNOWN = "?"
POWER_ON_PHASE_S = 10
"""So long after power-on the IPD does not take mutes reliably (measured: about 7 s)."""
MAYBE_OPEN_S = 30
"""So long after power-on an output of the IPD can be open in spite of its mute (measured)."""

_MAX_ATTEMPTS = 8
_MUTE_RETRY_S = 1.0
"""A wanted mute is never given up. After the first attempts it is repeated this often."""
_MAX_LATENCIES = 50
_OUTSIDE_CHANGE_SHOWN_S = 20
_TOLERANCES = {"eqhz": 0.6, "eqq": 0.051}
_DEFAULT_TOLERANCE = 0.006  # The IPD counts levels in steps of 0.01 dB

# What a job of the setup leaves behind, see borrow()
CHANGES_NOTHING = "lesen"
CHANGES_MUTES = "mute"
CHANGES_PRESET = "preset"


def value_kind(name):
    return name.split("/")[0]


def channel_number(name):
    """Number of the channel as printed on the amplifier."""
    return int(name.split("/")[1]) + 1


def open_channels(mutes):
    """mutes: {"mute/0": 0 or 1}"""
    return sorted(channel_number(name) for name, is_muted in mutes.items() if not is_muted)


class BorrowedAmp:
    """What a job of the setup has to know, and what shall happen after it."""

    def __init__(self, mute_watch):
        self._mute_watch = mute_watch
        self.was_switched_on = False
        self.mutes_afterwards = {}
        """{name: mute}. Outputs that somebody muted during the job stay muted."""

    def muted_channels(self):
        """Indices of the outputs that somebody muted during the job."""
        return self._mute_watch.muted_channels()

    def allowed_mutes(self):
        return self._mute_watch.apply(self.mutes_afterwards)


class ObservedAmp:
    amp_type = UNKNOWN
    channel_count = 0
    RANGES = {}
    """Kind of value -> (lowest, highest, digits)."""
    wants_values_in_standby = True

    def __init__(self, ip):
        self.ip = ip
        self.name = self.preset = UNKNOWN
        self.known_name = UNKNOWN  # Stays while the amplifier is missing
        self.lock = threading.RLock()
        self.controller = None
        self.is_ended = False

        # {name: value}
        self.current = {}
        self.wanted = {}
        self.initial = {}  # Before the program changed them
        self.confirmed = {}  # Wanted values that had arrived

        self._unsent_mutes = set()
        self._unproven = set()
        """Names of values that were sent and not read since, and of all new mutes. What was read
        before proves nothing: an earlier command can have arrived meanwhile, or somebody opened
        the output."""
        self._attempts = {}
        self._attempt_times = {}
        self._faults = {}
        self._latencies = []

        self.readings = {"ein": [], "aus": [], "red": [], "temp": []}
        self.statistics = Statistics(self.channel_count, reports_volts=self.amp_type == "CVR")
        self.is_sub = [False] * self.channel_count
        self.last_seen = 0.0
        self.fault = "verbinde ..."
        self._rate = 0.0

        # Group EQ
        self.band_map = {}  # {input: free bands used for the group EQ}
        self.band_hints = []
        self.input_eq_hint = ""
        self.needs_group_eq = False  # A new preset was loaded, so the group EQ is gone
        self.is_eq_changed_outside = False
        self.remembered_eq = None
        """The group EQ that may still be in the amplifier when it is read next: from the last run,
        see control/eq_memory.py, or from before another preset or a job."""
        self._was_read = False

        # Changes made at the amplifier
        self._was_interrupted = False
        self.outside_change = None  # (German text, time)
        self.is_live_in_setup = False
        self._muted_before_preset = set()

        # Jobs of the setup
        self.is_borrowed = False
        self.released = threading.Event()

        # Standby
        self.is_standby = None
        self.power_on_time = None
        self.standby_ready_time = None  # While standby is being prepared
        self.standby_fault = ""
        self.mutes_before_standby = {}  # Switched by the observer
        self.mutes_before_job = None  # Switched by a job of the setup
        self.has_stored_mutes = False
        self.mute_watch = MuteWatch()

    # ---------- Descriptions ----------

    @property
    def id(self):
        return f"{self.amp_type} {self.ip}"

    @property
    def is_ready(self):
        """Settings were read, so the reported preset name is up to date."""
        raise NotImplementedError

    @property
    def is_preparing_standby(self):
        return self.standby_ready_time is not None

    def display_name(self):
        if self.name.startswith(self.amp_type):
            return self.name
        return f"{self.amp_type} {self.ip if self.name == UNKNOWN else self.name}"

    def band_map_for_file(self):
        return {str(place): list(bands) for place, bands in self.band_map.items()}

    def seconds_since_power_on(self):
        """None if it was not switched on lately."""
        if self.power_on_time is None:
            return None
        return time.perf_counter() - self.power_on_time

    # ---------- Values ----------

    def is_same(self, name, a, b):
        """a: current value or None."""
        tolerance = _TOLERANCES.get(value_kind(name), _DEFAULT_TOLERANCE)
        return a is not None and abs(a - b) < tolerance

    def _is_reached(self, name):
        is_same = self.is_same(name, self.current.get(name), self.wanted[name])
        return is_same and name not in self._unproven

    def wanted_or_current(self, name, default=None):
        return self.wanted.get(name, self.current.get(name, default))

    def value_when_on(self, name):
        """What is wanted, also if it has not arrived yet. In standby all outputs are muted, then
        it is the mute that comes back."""
        if self.is_standby and name in self.mutes_to_restore():
            return self.mutes_to_restore()[name]
        return self.wanted_or_current(name)

    def set_wanted(self, name, value):
        """Returns a German fault text or None."""
        value_range = self.RANGES.get(value_kind(name))
        if value_range is None or not self.accepts(name, value):
            if not self.current:
                return "Die Werte werden noch gelesen, bitte gleich noch einmal"
            return "unbekannter Wert " + name
        value = float(value)
        if value != value:
            return "keine Zahl"
        low, high, digits = value_range
        if value != self.initial.get(name):  # The initial value goes back without rounding
            if value_kind(name) == "gain":
                high = self.highest_level(name)
            value = round(min(high, max(low, value)), digits)
        with self.lock:
            if name in self.current:
                self.initial.setdefault(name, self.current[name])
            self.wanted[name] = value
            self._require_proof(name)
            self.mute_watch.note(name, value)
            self.mutes_before_standby.pop(name, None)
            if self.mutes_before_job:
                self.mutes_before_job.pop(name, None)
            self.confirmed.pop(name, None)
            if self._is_reached(name):
                # Also while the amplifier is missing: a later difference is made by somebody else
                self.confirmed[name] = value
            self._attempts[name] = 0
            self._faults[name] = ""
        return None

    def highest_level(self, name):
        """A preset can be louder than the program offers. It must not drop at the first touch."""
        original = self.initial.get(name, self.current.get(name))
        high = self.RANGES["gain"][1]
        return high if original is None else max(high, original)

    def accepts(self, name, value):
        return name in self.current or self._is_early_mute(name, value)

    def _is_early_mute(self, name, value):
        """Right after a job the settings are not read yet, but muting must work at any time."""
        return bool(self.last_seen and value) and name in self.mute_names()

    def mute_names(self):
        return [mute_name(channel) for channel in range(self.channel_count)]

    def send_again(self, name, value):
        """Want a value and forget that it was confirmed or failed before."""
        self.wanted[name] = value
        self._require_proof(name)
        self._attempts[name] = 0
        self.confirmed.pop(name, None)

    # ---------- What was read must be newer than what was sent ----------

    def _require_proof(self, name):
        """A mute is sent at least once and only counts when it was read after that."""
        if self._is_wanted_mute(name):
            self._unsent_mutes.add(name)
            self._unproven.add(name)
        elif name in self._unsent_mutes:  # Taken back before it was sent
            self._unsent_mutes.discard(name)
            self._unproven.discard(name)

    def start_sending(self, name, value):
        """Call before sending. Returns False if something else is wanted by now."""
        with self.lock:
            if self.wanted.get(name) != value:
                return False
            self._unproven.add(name)
            return True

    def take_unsent_mutes(self):
        """Names of the mutes to send now. Afterwards they count as sent."""
        with self.lock:
            names = [] if self.is_borrowed else list(self._unsent_mutes)
            names = [name for name in names if not self._is_held_back(name)]
            self._unsent_mutes.difference_update(names)
        return names

    def sent_names(self):
        """Ask before reading and pass the answer to note_proof() afterwards."""
        with self.lock:
            return self._unproven - self._unsent_mutes

    def note_proof(self, names):
        """These were read after they had been sent, so `current` is up to date."""
        with self.lock:
            self._unproven -= names

    def _is_held_back(self, name):
        """In standby the IPD shows an older state, and no amplifier needs mutes."""
        return bool(self.is_standby) and (
            not self.wants_values_in_standby or name.startswith("mute")
        )

    def _is_due(self, name):
        """Whether to try (again) now."""
        if self._attempts.get(name, 0) < _MAX_ATTEMPTS:
            return True
        elapsed = time.perf_counter() - self._attempt_times.get(name, 0)
        return self._is_wanted_mute(name) and elapsed >= _MUTE_RETRY_S

    def _is_wanted_mute(self, name):
        return is_mute(name) and self.wanted.get(name) == 1

    def _waits_for_band(self, name):
        """An EQ band must never work with a level that is meant for later or was there before. So
        it is switched off before its other values change, and switched on after them."""
        if not name.startswith("eq"):
            return False
        band = name.split("/", 1)[1]
        # The CVR stores type and switch in one value, negative means off
        kind, lowest_on = ("eqein", 1) if "eqein" in self.RANGES else ("eqtyp", 0)
        switch = f"{kind}/{band}"
        if switch not in self.wanted or self._is_reached(switch):
            return False
        is_switching_on = self.wanted[switch] >= lowest_on
        if name != switch:
            return not is_switching_on
        others = (f"{other}/{band}" for other in self.RANGES if other.startswith("eq"))
        return is_switching_on and any(
            other != switch and other in self.wanted and not self._is_reached(other)
            for other in others
        )

    def pending_names(self):
        """Wanted values that have not arrived yet and can be sent now, mutes first."""
        with self.lock:
            for name, value in self.wanted.items():
                if self._is_reached(name):
                    # Also if it was so before: a later difference was made by somebody else
                    self.confirmed[name] = value
            names = [
                name
                for name in self.wanted
                if not self._is_reached(name)
                and self._is_due(name)
                and not self._is_held_back(name)
                and not self._waits_for_band(name)
            ]
            return sorted(names, key=lambda name: not self._is_wanted_mute(name))

    def store_result(self, name, value, has_arrived, latency_ms):
        """value: what was sent. Meanwhile something else can be wanted."""
        with self.lock:
            if has_arrived:
                self._faults[name] = ""
                self._attempts[name] = 0
                self.confirmed[name] = value
                self._latencies = [*self._latencies, latency_ms][-_MAX_LATENCIES:]
            else:
                self._attempts[name] = self._attempts.get(name, 0) + 1
                self._attempt_times[name] = time.perf_counter()
                self._faults[name] = f"nicht bestätigt ({self._attempts[name]}. Versuch)"

    def _is_open(self, name):
        return self.wanted_or_current(name) == 0 and self.current.get(name) != 1

    def values_to_take_back(self):
        """{name: value from before the program changed it}, but what is muted now stays muted."""
        with self.lock:
            return {
                name: 1 if is_mute(name) and not self._is_open(name) else value
                for name, value in self.initial.items()
            }

    def reset(self):
        """Want everything as it was before the program changed it. Never opens an output."""
        with self.lock:
            self.mutes_before_standby = {}
            self.needs_group_eq = False
            for name, value in self.values_to_take_back().items():
                self.send_again(name, value)

    # ---------- Changes made at the amplifier ----------

    def note_interruption(self):
        """Nobody knows what happens at the amplifier until its settings are read again."""
        self._was_interrupted = True

    def insist_on_quiet_values(self):
        """Call after reading all settings. After a power cut an amplifier can start with an older
        state. So after an interruption a difference only counts as a change by hand if it makes
        the amplifier quieter."""
        if not self._was_interrupted:
            return
        self._was_interrupted = False
        with self.lock:
            names = [name for name in self.wanted if self._is_louder_than_wanted(name)]
            for name in names:
                self.send_again(name, self.wanted[name])
        if names and self.controller:
            self.controller.report_insisting(self, names)

    def _is_louder_than_wanted(self, name):
        current = self.current.get(name)
        if current is None or self._is_reached(name) or self._is_held_back(name):
            return False
        if value_kind(name) == "gain":
            return current > self.wanted[name]
        return self._is_wanted_mute(name)

    def was_changed_outside(self, name):
        """Our value had arrived and is different now."""
        keeps_own_values = self.controller and self.controller.keeps_own_values
        return (
            not keeps_own_values
            and self.current.get(name) is not None
            and self.confirmed.get(name) == self.wanted.get(name)
        )

    def adopt_outside_change(self, name):
        if self.controller:
            old_value, new_value = self.wanted.get(name), self.current.get(name)
            self.controller.adopt_change(self, name, old_value, new_value)

    # ---------- Presets ----------

    def set_free_bands(self, free_bands):
        """free_bands: {input: [bands]}. The group EQ uses the first four of each input."""
        with self.lock:
            self.band_map = {place: bands[:GROUP_EQ_BANDS] for place, bands in free_bands.items()}
            self.band_hints = [
                f"Eingang {place + 1}: nur {len(bands)} freie EQ-Bänder, Gruppen-EQ unvollständig"
                for place, bands in free_bands.items()
                if len(bands) < GROUP_EQ_BANDS
            ]

    def _remembered_bands(self):
        """{input: bands} of the group EQ that may still be there, or None."""
        if not self.remembered_eq:
            return None
        return {int(place): bands for place, bands in self.remembered_eq["baender"].items()}

    def _adopt_remembered_eq(self, current):
        """current: values read with the remembered bands. Returns whether the amplifier still has
        the group EQ, perhaps a step before it or changed by hand."""
        remembered, self.remembered_eq = self.remembered_eq, None
        found = self._find_remembered_values(remembered, current)
        is_changed = not found
        if is_changed:
            found = self._find_changed_bands(remembered, current)
        if not any(value for name, value in found.items() if name.startswith("eqdb")):
            return False
        with self.lock:
            self.wanted.update(found)
            self.confirmed.update(found)
            self.initial.update(remembered["start"])
            self.is_eq_changed_outside = is_changed
            is_older = not is_changed and found != remembered["werte"]
            self.needs_group_eq = is_older or bool(remembered.get("fehlt"))
        return True

    def _find_changed_bands(self, remembered, current):
        """Somebody changed the group EQ while nobody was watching. A band with our frequency and
        quality is ours. Otherwise the group EQ would be taken for a part of the preset and come on
        top of itself. Empty if there is no such band."""
        wanted = remembered["werte"]
        possible = {
            name: [value, *remembered.get("moeglich", {}).get(name, ())]
            for name, value in wanted.items()
        }

        def is_ours(band):
            others = [f"{kind}/{band}" for kind in ("eqhz", "eqq", "eqtyp", "eqein")]
            return all(
                any(self.is_same(name, current.get(name), value) for value in possible[name])
                for name in others
                if name in wanted
            )

        bands = [
            name.split("/", 1)[1]
            for name, levels in possible.items()
            if name.startswith("eqdb") and any(levels)
        ]
        is_any_ours = any(current.get(f"eqdb/{band}") and is_ours(band) for band in bands)
        return {name: current[name] for name in wanted if name in current} if is_any_ours else {}

    def _remember_eq(self):
        """Before everything is forgotten: the next preset can contain our group EQ, for example if
        it was read from this amplifier. Or the job failed and nothing has changed."""
        wanted = {name: value for name, value in self.wanted.items() if name.startswith("eq")}
        if not wanted or not self.band_map:
            return
        self.remembered_eq = {
            "baender": self.band_map_for_file(),
            "werte": wanted,
            "start": {name: self.initial[name] for name in wanted if name in self.initial},
            "moeglich": {name: [self.current[name]] for name in wanted if name in self.current},
        }

    def _find_remembered_values(self, remembered, current):
        """Empty if one of the values is not from us."""
        start = remembered["start"]
        possible = remembered.get("moeglich", {})
        found = {}
        for name, value in remembered["werte"].items():
            candidates = [value, *possible.get(name, ()), start.get(name, value)]
            matches = [v for v in candidates if self.is_same(name, current.get(name), v)]
            if not matches:
                return {}
            found[name] = matches[0]
        return found

    def _finish_reading(self, *, is_first_of_preset):
        """is_first_of_preset: nothing was known, so nothing could be sent."""
        self.remembered_eq = None  # Either it was found or it is gone
        is_first = not self._was_read
        self._was_read = True
        if is_first:
            self._was_interrupted = False  # Nothing was known before that could differ now
        if self.controller and is_first:
            self.controller.amp_was_read(self)
        elif self.controller and is_first_of_preset:
            self.controller.mark_missing_eq()

    def was_only_renamed(self, current):
        """If our EQ values are still in their bands, the preset was saved, not loaded. The levels
        must fit, too: the group EQ can have been sent right after another preset was loaded."""
        used_places = {
            name.split("/", 1)[1]
            for name, value in self.wanted.items()
            if name.startswith("eqdb") and value
        }
        known = {
            **{name: value for name, value in self.current.items() if name.startswith("gain")},
            **{name: value for name, value in self.confirmed.items() if name.startswith("gain")},
        }
        expected = {
            **{name: value for name, value in known.items() if name not in self._unproven},
            **{
                name: value
                for name, value in self.wanted.items()
                if name.startswith("eq") and name.split("/", 1)[1] in used_places
            },
        }
        return bool(used_places) and all(
            self.is_same(name, current.get(name), value) for name, value in expected.items()
        )

    def _unconfirmed_mutes(self):
        """Names of the mutes that are wanted but have not arrived yet."""
        return [
            name
            for name in self.wanted
            if self._is_wanted_mute(name) and self.confirmed.get(name) != 1
        ]

    def forget_values(self):
        """Another preset was loaded: nothing known before is valid any more."""
        with self.lock:
            self._remember_eq()
            names = {*self.wanted, *self.current}
            self._muted_before_preset = {
                name
                for name in names
                if name.startswith("mute") and self.wanted_or_current(name) == 1
            }
            # A mute that has not arrived yet was meant for whatever is playing now. And after an
            # interruption nobody was there who could have opened the output on purpose
            kept_mutes = (
                [name for name in self.wanted if self._is_wanted_mute(name)]
                if self._was_interrupted
                else self._unconfirmed_mutes()
            )
            had_group_eq = any(name.startswith("eq") for name in self.wanted)
            self.needs_group_eq = self.needs_group_eq or had_group_eq
            for values in (self.wanted, self.initial, self._faults, self._attempts, self.confirmed):
                values.clear()
            self.current = {}
            self._forget_proofs()
            self.mutes_before_job = None
            self.mutes_before_standby = {}
            self.is_eq_changed_outside = False
            for name in kept_mutes:
                self.send_again(name, 1)
        if self.controller:
            self.controller.preset_changed(self)

    # ---------- Jobs of the setup ----------

    @contextlib.contextmanager
    def borrow(self, effect):
        """The amplifier belongs to a job of the setup. effect: one of CHANGES_..."""
        if self.is_borrowed:
            raise RuntimeError("Mit dieser Endstufe läuft schon ein Auftrag")
        if self.is_preparing_standby:
            raise RuntimeError("Die Endstufe geht gerade in den Standby, bitte kurz warten")
        self.released.clear()
        with self.lock:
            # Before standby the observer mutes by itself. That is no wish of the user
            self.mute_watch.start(
                name for name in self._unconfirmed_mutes() if self.mutes_before_standby.get(name, 1)
            )
        self.is_borrowed = True
        borrowed = BorrowedAmp(self.mute_watch)
        try:
            if self.last_seen and not self.released.wait(20):
                raise RuntimeError("Die Endstufe ist noch beschäftigt, bitte noch einmal versuchen")
            yield borrowed
        except NothingChangedError:
            effect = CHANGES_NOTHING  # Groups, undo and the group EQ are still right
            raise
        finally:
            if effect == CHANGES_NOTHING:
                self.note_interruption()
            else:
                self._forget_mutes()
            if effect == CHANGES_PRESET:
                self.mutes_before_job = None
                self.forget_values()
                self._muted_before_preset = set()
                self.band_map = {}
                self._forget_preset()
            with self.lock:
                if effect != CHANGES_NOTHING:
                    for name, value in borrowed.allowed_mutes().items():
                        self.send_again(name, value)
                self.mute_watch.stop()
            if borrowed.was_switched_on:
                self._note_power_on()
            self._require_reading()
            self.is_borrowed = False

    def _forget_mutes(self):
        """Old wishes about mutes must never come back by themselves."""
        with self.lock:
            for values in (
                self.wanted,
                self.initial,
                self.confirmed,
                self._attempts,
                self._faults,
            ):
                for name in [name for name in values if name.startswith("mute")]:
                    del values[name]
            self._forget_proofs()
            self.is_standby = None
            self.power_on_time = None
            self.mutes_before_standby = {}
            self.standby_fault = ""

    def _forget_proofs(self):
        self._unsent_mutes.clear()
        self._unproven.clear()

    def _note_power_on(self):
        """Hook for the IPD."""

    def _forget_preset(self):
        """Hook for the IPD."""

    def _require_reading(self):
        """Read all settings again before anything else."""
        raise NotImplementedError

    # ---------- Standby ----------

    def mutes_after_power_on(self):
        """{name: mute} as before standby, or as the amplifier reports them now."""
        mutes = {
            name: self.wanted.get(name, value)
            for name, value in self.current.items()
            if name.startswith("mute") and value is not None
        }
        if self.mutes_before_job and mutes and all(mutes.values()):
            return {**mutes, **self.mutes_before_job}
        return mutes

    def mutes_to_restore(self):
        return self.mutes_before_standby or self.mutes_after_power_on()

    # ---------- Readings ----------

    def store_readings(self):
        """Call after `readings` were updated."""
        now = time.perf_counter()
        elapsed = 0.0
        if self.last_seen:
            interval = now - self.last_seen
            self._rate = 0.9 * self._rate + 0.1 / max(interval, 1e-4)
            elapsed = min(1.0, interval)
        self.last_seen = now
        self.fault = ""
        self.statistics.add(self.readings, elapsed)

    # ---------- State for the page ----------

    def _describe_pending(self):
        pending = {}
        for name in self.wanted:
            is_held_back = self._is_held_back(name)
            is_same = self.is_same(name, self.current.get(name), self.wanted[name])
            if self._is_reached(name) or (is_held_back and is_same):
                continue
            pending[name] = self._faults.get(name) or "wird gesendet"
            if is_held_back:
                pending[name] = "Standby: wird nach dem Einschalten gesetzt"
        return pending

    def _describe_fault(self):
        seconds = self.seconds_since_power_on()
        if self.fault and seconds is not None and seconds < POWER_ON_PHASE_S:
            return "IPD startet noch"
        return self.fault or self.standby_fault

    def _describe_outside_change(self):
        if not self.outside_change:
            return ""
        text, change_time = self.outside_change
        return text if time.perf_counter() - change_time < _OUTSIDE_CHANGE_SHOWN_S else ""

    def _describe_standby(self):
        now = time.perf_counter()
        seconds_to_standby = None
        if self.is_preparing_standby:
            seconds_to_standby = max(0, round(self.standby_ready_time - now))
        seconds_maybe_open = 0
        if self.power_on_time is not None:
            seconds_maybe_open = max(0, round(MAYBE_OPEN_S - (now - self.power_on_time)))
        reopened = {
            name: 0
            for name in self._muted_before_preset
            if self.current.get(name) == 0 and name not in self.wanted
        }
        return {
            "standby": self.is_standby,
            "dicht": self.has_stored_mutes,
            "vorb": seconds_to_standby,
            "oeffnet": open_channels(self.mutes_to_restore()) if self.is_standby else [],
            "wieder_offen": open_channels(reopened),
            "offen_s": seconds_maybe_open,
        }

    def _describe_connection(self):
        latencies = sorted(self._latencies)
        age = None
        if self.last_seen:
            age = round((time.perf_counter() - self.last_seen) * 1000)
        return {
            "alter_ms": age,
            "rate": round(self._rate, 1),
            "ms": latencies[len(latencies) // 2] if latencies else None,
            "ms_max": latencies[-1] if latencies else None,
        }

    def describe(self):
        """One entry of "amps" in the answer to /stand. The field names belong to the page."""
        with self.lock:
            return {
                "ip": self.ip,
                "typ": self.amp_type,
                "name": self.name,
                "preset": self.preset,
                "kanaele": self.channel_count,
                "id": self.id,
                "sub": self.is_sub,
                "leih": self.is_borrowed,
                "ist": dict(self.current),
                "soll": dict(self.wanted),
                "warten": self._describe_pending(),
                "mess": self.readings,
                "fehler": self._describe_fault(),
                "hinweis": list(self.band_hints),
                "eq_aus": self.input_eq_hint,
                "eq_neu": self.needs_group_eq,
                "eq_fremd": self.is_eq_changed_outside,
                "fremd": self._describe_outside_change(),
                **self._describe_standby(),
                **self._describe_connection(),
            }
