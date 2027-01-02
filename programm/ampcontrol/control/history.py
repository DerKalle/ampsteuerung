# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Undo."""

import copy
import time
from dataclasses import dataclass, field

_MAX_STEPS = 100
_SAME_ACTION_S = 1.5
"""The same action within this time, like a moving slider, is one step."""


@dataclass
class Step:
    """State before an action."""

    key: str
    """Actions with the same key can become one step."""
    text: str
    """What the user reads before and after taking it back."""
    groups: dict
    opened_before_mute_all: set
    can_merge: bool = False
    clock: float = 0.0
    number: int = 0
    values: dict = field(default_factory=dict)  # {(amp id, value name): value}


class History:
    def __init__(self):
        self.steps = []
        self._last_number = 0

    def record(self, step, values):
        """Remember the values before an action. Returns False if it continues the last step."""
        step.clock = time.monotonic()
        last = self.steps[-1] if self.steps else None
        is_same = (
            last
            and last.can_merge
            and step.can_merge
            and last.key == step.key
            and step.clock - last.clock < _SAME_ACTION_S
        )
        if is_same:
            last.clock = step.clock
            last.text = step.text
            last.values = {**values, **last.values}  # The oldest value counts
            return False
        self._last_number += 1
        step.number = self._last_number
        step.values = dict(values)
        self.steps.append(step)
        del self.steps[:-_MAX_STEPS]
        return True

    def clear(self):
        self.steps.clear()

    def forget_amp(self, amp_id):
        """After a preset change the old values of this amplifier mean nothing any more."""
        for step in self.steps:
            step.values = {key: value for key, value in step.values.items() if key[0] != amp_id}

    def snapshot(self):
        """Copy, to restore it if an action turns out to be impossible."""
        return copy.copy(self.steps)
