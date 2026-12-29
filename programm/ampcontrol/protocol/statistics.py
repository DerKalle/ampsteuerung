# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Collects the readings of one amplifier for the recording and for the charts."""

import collections
import math
import threading
import time
from dataclasses import dataclass

_HISTORY_STEP_S = 5
_HISTORY_LENGTH = 4320  # Six hours
_MEAN_POWER_TIME_S = 30
"""Time constant of the long-term voltage, similar to a voice coil."""

_INPUT_REFERENCE_GAIN = 43
"""The CVR reports its input as if this gain was set (measured)."""
_DEFAULT_AMP_GAIN = 37
_COLLECTED = ("ein", "aus", "red", "strom", "va", "dauer")
_MAX_PLAUSIBLE_TEMPERATURE = 200


@dataclass
class _Sample:
    highest: float
    sum: float = 0.0
    square_sum: float = 0.0
    count: int = 0

    def add(self, value):
        self.highest = max(self.highest, value)
        self.sum += abs(value)
        self.square_sum += value * value
        self.count += 1


class Second:
    """Readings of one second, by name as in the readings, with one value for each channel."""

    def __init__(self, samples, channel_count):
        self._samples = samples
        self._channel_count = channel_count

    def _values(self, name, calculate):
        keys = [(name, channel) for channel in range(self._channel_count)]
        return [round(calculate(self._samples[key]), 3) for key in keys if key in self._samples]

    def highest(self, name):
        return self._values(name, lambda sample: sample.highest)

    def mean(self, name):
        return self._values(name, lambda sample: sample.sum / sample.count)

    def rms(self, name):
        return self._values(name, lambda s: math.sqrt(s.square_sum / s.count))


class Statistics:
    def __init__(self, channel_count, *, reports_volts):
        """reports_volts: the CVR reports volts and amperes, the IPD decibels."""
        self.history = collections.deque(maxlen=_HISTORY_LENGTH)
        """Points for the charts, as sent to the page."""
        self._channel_count = channel_count
        self._reports_volts = reports_volts
        self._mean_squares = [0.0] * channel_count
        self._samples = {}
        self._lock = threading.Lock()
        self._point = None  # Last point of the history, still changing

    # ---------- Every reading ----------

    def add(self, readings, elapsed):
        """Take the readings into account and add the calculated values to them."""
        if self._reports_volts:
            readings["dauer"] = self._update_mean_voltage(readings, elapsed)
        with self._lock:
            readings["va"] = self._calculate_power(readings)
            for name in _COLLECTED:
                for channel, value in enumerate(readings.get(name) or []):
                    self._add_sample(readings, name, channel, value)

    def _update_mean_voltage(self, readings, elapsed):
        share = 1 - math.exp(-elapsed / _MEAN_POWER_TIME_S)
        for channel, volts in enumerate(readings.get("aus") or []):
            old = self._mean_squares[channel]
            self._mean_squares[channel] = old + (volts * volts - old) * share
        return [round(math.sqrt(value), 3) for value in self._mean_squares]

    def _calculate_power(self, readings):
        """Volts times amperes of the same message."""
        if not self._reports_volts:
            return []
        volts, amperes = readings.get("aus") or [], readings.get("strom") or []
        return [round(v * a, 2) for v, a in zip(volts, amperes)]

    def _add_sample(self, readings, name, channel, value):
        if name == "ein" and self._reports_volts:  # Volts at the socket
            gains = readings.get("amp_gain") or [_DEFAULT_AMP_GAIN] * self._channel_count
            value *= 10 ** ((_INPUT_REFERENCE_GAIN - gains[channel]) / 20)
        if name == "red":
            value = abs(value)
        self._samples.setdefault((name, channel), _Sample(value)).add(value)

    # ---------- Every second ----------

    def take_second(self):
        with self._lock:
            samples, self._samples = self._samples, {}
        return Second(samples, self._channel_count)

    def update_history(self, second, temperatures, *, is_missing):
        """One point every 5 s with the highest values. Empty while the amplifier is missing."""
        step = int(time.time()) // _HISTORY_STEP_S
        if self._point is None or self._point["t"] != step:
            if self._point:
                self.history.append(self._point)
            self._point = {"t": step, "aus": [], "dauer": [], "red": [], "temp": None}
        if is_missing:
            return
        for name in ("aus", "dauer", "red"):
            old, new = self._point[name], second.highest(name)
            both = [max(pair) for pair in zip(old, new)]
            self._point[name] = both or old or new
        plausible = [t for t in temperatures or [] if t < _MAX_PLAUSIBLE_TEMPERATURE]
        self._point["temp"] = max(plausible) if plausible else None
