# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""How much louder an output can get by a change or a conversion."""

import cmath
import math
from typing import Callable, Dict, NamedTuple, Set

from .response import decibels

LOUDER_LIMIT_DB = 6.01
"""More than this needs the consent of the user."""

_LOWEST_HZ = 5
_HIGHEST_HZ = 20000
_POINTS_PER_OCTAVE = 12
_REFINED_PEAKS = 4
_REFINEMENT = 8
_FLAT_DB = 0.1
"""Below this difference the change is the same at all frequencies."""
_SILENT_DB = -300.0
_SMOOTHING = 2 ** (1 / 6) - 2 ** (-1 / 6)
"""Bandwidth of a third of an octave, relative to its center."""
_MAX_COHERENCE = 0.99
"""Two inputs are never so equal that they cancel each other completely, so 23 dB are the limit."""
_TOGETHER = "together"


class Input(NamedTuple):
    """Way of an input to the output."""

    level: float  # dB
    respond: Callable
    delay_ms: float = 0


class Output(NamedTuple):
    level: float  # dB
    respond: Callable
    inputs: Dict[int, Input]
    frequencies: Set[float]
    """Where narrow filters have their peak, so that they are not missed."""


def _power_of_sum(signals, frequency):
    """Power if all inputs carry the same signal. signals: [(complex factor, delay in ms)].

    Two inputs with different delay cancel each other at many single frequencies. Nobody hears
    that one by one, so the interference is averaged over a third of an octave.
    """
    power = sum(abs(factor) ** 2 for factor, _ in signals)
    for index, (factor, delay) in enumerate(signals):
        for other_factor, other_delay in signals[:index]:
            periods = frequency * (delay - other_delay) / 1000
            rotation = cmath.rect(1, -2 * math.pi * periods)
            x = math.pi * periods * _SMOOTHING
            coherence = _MAX_COHERENCE * (math.sin(x) / x if x else 1)
            power += 2 * coherence * (factor * other_factor.conjugate() * rotation).real
    return max(0, power)


def _levels(output, frequency):
    """Level in dB for each input alone, and for the same signal on all inputs."""
    own = output.level + decibels(output.respond(frequency))
    signals = {
        key: (10 ** (input_.level / 20) * input_.respond(frequency), input_.delay_ms)
        for key, input_ in output.inputs.items()
    }
    levels = {key: own + decibels(factor) for key, (factor, _) in signals.items()}
    together = math.sqrt(_power_of_sum(list(signals.values()), frequency))
    levels[_TOGETHER] = own + decibels(together)
    return levels


def _test_frequencies(*outputs):
    steps = math.ceil(math.log2(_HIGHEST_HZ / _LOWEST_HZ) * _POINTS_PER_OCTAVE)
    grid = {_LOWEST_HZ * 2 ** (i / _POINTS_PER_OCTAVE) for i in range(steps)} | {_HIGHEST_HZ}
    centers = set().union(*(output.frequencies for output in outputs))
    return sorted(grid | {hz for hz in centers if _LOWEST_HZ <= hz <= _HIGHEST_HZ})


class _Comparison:
    def __init__(self, before, after, audible_range_db):
        self._before = before
        self._after = after
        self._frequencies = _test_frequencies(before, after)
        rows = [_levels(after, frequency) for frequency in self._frequencies]
        self._floors = {
            key: _SILENT_DB
            if audible_range_db is None
            else max(row[key] for row in rows) - audible_range_db
            for key in rows[0]
        }

    def _increase_at(self, frequency):
        old = _levels(self._before, frequency)
        return max(
            # An input that is new here is compared with everything that was heard before
            max(self._floors[key], level) - max(self._floors[key], old.get(key, old[_TOGETHER]))
            for key, level in _levels(self._after, frequency).items()
        )

    def _rate(self, frequencies):
        return [(self._increase_at(frequency), frequency) for frequency in frequencies]

    def find_largest(self):
        changes = self._rate(self._frequencies)
        peaks = [
            change
            for i, change in enumerate(changes)
            if change[0] == max(changes[max(0, i - 1) : i + 2])[0]
        ]
        best = sorted(peaks)[-_REFINED_PEAKS:]
        # Steep crossovers change by several dB from one point of the grid to the next
        nearby = [
            min(_HIGHEST_HZ, frequency * 2 ** (i / _POINTS_PER_OCTAVE / _REFINEMENT))
            for _, frequency in best
            for i in range(1 - _REFINEMENT, _REFINEMENT)
        ]
        largest, frequency = max(best + self._rate(nearby))
        is_flat = largest - min(changes)[0] <= _FLAT_DB
        return largest, 0 if is_flat else frequency


def find_largest_increase(before, after, audible_range_db=None):
    """Largest increase between 5 Hz and 20 kHz: (dB, Hz). Hz is 0 if it is the same everywhere.

    The result is never less than what one input alone or the same signal on all inputs causes.
    audible_range_db: everything further below the loudest frequency counts as equally silent.
    Crossovers need that, because they differ most where nothing is left of the signal.
    """
    return _Comparison(before, after, audible_range_db).find_largest()


def describe_frequency(frequency):
    if frequency < 1000:
        return f"{frequency:.0f} Hz"
    return f"{frequency / 1000:.1f} kHz".replace(".", ",")
