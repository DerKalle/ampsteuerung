# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Everything that is operated during an event: levels, mutes, groups, group EQ and undo.

Knows no protocol. It only sets wanted values of the amplifiers, which check the limits, send them
and read them back.
"""

import contextlib
import copy
import json
import math
import os
import threading
import time

from ..errors import UserError
from ..limits import GROUP_EQ_BANDS
from ..storage import hide_file, try_all, write_json
from .eq_memory import EqMemory
from .groups import (
    EQ_FIELDS,
    Rig,
    amp_id,
    channel_id,
    channel_ids,
    copy_eq,
    flat_eq,
    forget_base_levels,
    new_group,
)
from .history import History, Step
from .journal import Journal
from .mute_memory import MuteMemory
from .regrouping import check_selection, keep_new_channels, load_channel_list, regroup, rename
from .saved_states import SavedStates
from .wording import (
    decimal,
    describe_changes,
    describe_place,
    describe_value,
    is_risky,
    signed_decibels,
)

_DEFAULT_GROUP = "Alle"
_GAIN_RANGE = (-60, 20)
_BALANCE_RANGE = (-12, 12)
_ROUNDING_DB = 0.05
_LEVEL_STEP_DB = 0.1
_BAND_RANGES = {"hz": (20, 20000, 0), "db": (-12, 12, 1), "q": (0.4, 25, 1)}
"""Lowest and highest value, digits."""


def finite_number(value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("keine Zahl")
    return value


def _limited(value, low, high, digits=1):
    return round(min(high, max(low, finite_number(value))), digits)


def _raise_faults(faults):
    if faults:
        raise UserError("; ".join(faults))


class Controller:
    def __init__(self, folder):
        self.amps = Rig()
        self.lock = threading.RLock()
        self.journal = Journal(os.path.join(folder, "protokoll.csv"))
        self.saved_states = SavedStates(os.path.join(folder, "staende"))
        self.history = History()
        self.keeps_own_values = False
        """True: changes made at the amplifier are overwritten instead of adopted."""
        self._mute_memory = MuteMemory(os.path.join(folder, "alles_stumm.json"))
        self._opened_before_mute_all = self._mute_memory.recall_opened() or None
        self._is_all_muted = False
        """Since "all muted" nobody has opened anything. Then new amplifiers are muted, too."""
        self._groups_path = os.path.join(folder, "gruppen.json")
        self._left_out_path = os.path.join(folder, "ohne_gruppe.json")
        self._left_out = load_channel_list(self._left_out_path)
        """Channels that the user took out of all groups. They do not join by themselves."""
        self.groups = self._load_groups()
        self._eq_memory = EqMemory(os.path.join(folder, "gruppen_eq.json"))

    # ---------- Amplifiers ----------

    def add_amp(self, amp):
        """New amplifiers join the default group as long as it is the only one, also in the undo
        steps. Otherwise undo would take them out again."""
        with self.lock:
            self.amps[amp_id(amp)] = amp
            amp.controller = self
            amp.remembered_eq = self._eq_memory.recall_amp(amp_id(amp))
            for groups in (self.groups, *(step.groups for step in self.history.steps)):
                if list(groups) != [_DEFAULT_GROUP]:
                    continue
                members = groups[_DEFAULT_GROUP]["kanaele"]
                known = {*members, *self._left_out}
                members += [channel for channel in channel_ids(amp) if channel not in known]

    def remove_amp(self, amp):
        with self.lock:
            self.amps.pop(amp_id(amp), None)
            own_channels = channel_ids(amp)
            for group in self.groups.values():
                group["kanaele"] = [c for c in group["kanaele"] if c not in own_channels]
                forget_base_levels(group, amp)
            self.history.clear()
            self._save_groups()

    def preset_changed(self, amp):
        """The amplifier loaded another preset. Old values are void, nothing is sent by itself."""
        with self.lock:
            for step in self.history.steps:
                for group in step.groups.values():
                    forget_base_levels(group, amp)
                step.opened_before_mute_all = self._without_amp(step.opened_before_mute_all, amp)
            # Other outputs belong to the new preset, so "open again" must not open them
            self._opened_before_mute_all = self._without_amp(self._opened_before_mute_all, amp)
            for group in self.groups.values():
                forget_base_levels(group, amp)
            self.history.forget_amp(amp_id(amp))
            self.log(f"{amp.display_name()}: anderes Preset geladen ({amp.preset})")

    @staticmethod
    def _without_amp(opened, amp):
        """opened: see _opened_before_mute_all"""
        return {key for key in opened or () if key[0] != amp_id(amp)} or None

    # ---------- Helpers ----------

    def log(self, text, *, replace=False):
        with self.lock:
            self.journal.add(text, replace=replace)

    def write_files(self, *, now=False):
        """Called every second and at the end. Raises the first fault after trying all files."""
        with self.lock:
            self.journal.write(now=now)
            faults = try_all(
                lambda: self._eq_memory.store(self.groups, self.amps),
                lambda: self._mute_memory.store(self._opened_before_mute_all, self.amps),
            )
        if faults:
            raise faults[0]

    def _send(self, values):
        """Set wanted values {(amp id, name): value}. Returns German fault texts."""
        if not any(name.startswith("eq") for _, name in values):
            return self._set_wanted_values(values)
        # The observers need the lock to send. So the file always knows the EQ before the amplifier
        # has it, even if the program crashes right now.
        with contextlib.ExitStack() as locks:
            for id_ in dict.fromkeys(id_ for id_, _ in values):
                if id_ in self.amps:
                    locks.enter_context(self.amps[id_].lock)
            self._eq_memory.note_values(self.amps)
            faults = self._set_wanted_values(values)
            with contextlib.suppress(OSError):  # A full disk, the recorder reports it
                self._eq_memory.store(self.groups, self.amps)
        return faults

    def _set_wanted_values(self, values):
        self._note_opening(values)
        faults = []
        for (id_, name), value in values.items():
            amp = self.amps.get(id_)
            fault = amp.set_wanted(name, value) if amp else "Endstufe fehlt"
            if fault:
                faults.append(f"{id_}: {fault}")
        return faults

    def _note_opening(self, values):
        """Somebody opens an output, so "all muted" is over for amplifiers that appear later."""
        if any(name.startswith("mute") and not value for (_, name), value in values.items()):
            self._is_all_muted = False

    def _wanted_values(self, keys):
        """Current wanted values; what was never set counts as it is in the amplifier."""
        values = {}
        for id_, name in keys:
            amp = self.amps.get(id_)
            value = amp.wanted.get(name, amp.current.get(name)) if amp else None
            if value is not None:
                values[(id_, name)] = value
        return values

    def _create_step(self, text, key, *, can_merge):
        return Step(
            key=key or text,
            text=text,
            can_merge=can_merge,
            groups=copy.deepcopy(self.groups),
            opened_before_mute_all=copy.copy(self._opened_before_mute_all),
        )

    def _record(self, keys, text, *, key=None, can_merge=False):
        """Call before a change. text: what the user reads at the undo button. key: default is the
        text. Returns False if it continues the last undo step."""
        step = self._create_step(text, key, can_merge=can_merge)
        return self.history.record(step, self._wanted_values(keys))

    # ---------- Single values ----------

    def set_value(self, id_, name, value):
        """Level or mute of one channel. name: "gain/0", "mute/0" ..."""
        with self.lock:
            amp = self.amps[id_]
            earlier_steps = self.history.snapshot()
            text = f"{amp.display_name()} {describe_place(amp, name)}"
            action = "Pegel" if name.startswith("gain") else describe_value(name, value)
            step_text, key = f"{text} {action}", f"{id_} {name}"
            is_new = self._record([(id_, name)], step_text, key=key, can_merge=True)
            fault = amp.set_wanted(name, value)
            if fault:
                self.history.steps = earlier_steps
                raise UserError(fault)
            self._note_opening({(id_, name): amp.wanted[name]})
            self._forget_opened([(id_, name)])
            if name.startswith("gain"):
                self._move_base_level(f"{id_}/{name.split('/')[1]}", amp.wanted[name])
            old_value = self.history.steps[-1].values.get((id_, name), amp.wanted[name])
            lines = describe_changes([(amp, {name: (old_value, amp.wanted[name])})])
            self.log(lines[0], replace=not is_new)

    def _move_base_level(self, channel, level):
        for group in self.groups.values():
            if channel in group["basis"]:
                group["basis"][channel] = level - self.amps.level_offset(group, channel)

    def set_keeps_own_values(self, keeps):
        with self.lock:
            self.keeps_own_values = keeps
            effect = (
                "gesperrt, das Programm schreibt seine Werte zurück"
                if keeps
                else "werden übernommen"
            )
            self.log("Änderungen am Gerät: " + effect)

    # ---------- Mute ----------

    def mute_group(self, name, is_muted):
        with self.lock:
            values = {}
            for channel in self.groups[name]["kanaele"]:
                amp, index = self.amps.channel(channel)
                # Right after a job the settings are not known yet, but muting must work
                if amp and (f"mute/{index}" in amp.current or (is_muted and amp.last_seen)):
                    values[(amp_id(amp), f"mute/{index}")] = 1 if is_muted else 0
            self._record(values, f"Gruppe {name} {'stumm' if is_muted else 'offen'}")
            self._forget_opened(values)
            faults = self._send(values)
            self.log(f"{name}: {'stumm' if is_muted else 'offen'}")
        _raise_faults(faults)

    def _mute_values(self):
        return {
            (id_, name): amp.wanted.get(name, value)
            for id_, amp in self.amps.items()
            for name, value in amp.current.items()
            if name.startswith("mute")
        }

    def mute_all(self):
        with self.lock:
            for amp in self.amps.values():
                # What is in standby right now stays muted after it, too
                amp.mutes_before_job = None
                amp.mutes_before_standby = {}
            current = self._mute_values()
            opened = {key for key, is_muted in current.items() if not is_muted}
            values = dict.fromkeys(current, 1)
            for id_, amp in self.amps.items():
                if amp.last_seen:  # Also right after a job, when the settings are not known yet
                    values.update({(id_, name): 1 for name in amp.mute_names()})
            self._record(values, "Alles stumm")
            self._is_all_muted = True
            # A second press finds nothing open and must not forget the first one
            self._opened_before_mute_all = opened or self._opened_before_mute_all or set()
            faults = self._send(values)
            with contextlib.suppress(OSError):  # A full disk, the recorder reports it
                self._mute_memory.store(self._opened_before_mute_all, self.amps, is_new=True)
            self.log("Alles stumm")
        _raise_faults(faults)

    def open_again(self):
        """Open only what "mute all" muted and nobody touched since."""
        with self.lock:
            opened = self._opened_before_mute_all or set()
            values = {
                (id_, name): 0
                for id_, name in self._mute_values()
                if (id_, name) in opened and self.amps[id_].wanted.get(name) == 1
            }
            self._record(values, "Wieder an nach „Alles stumm“")
            self._opened_before_mute_all = None
            faults = self._send(values)
            self.log("Alles wieder wie vor „Alles stumm“")
        _raise_faults(faults)

    def _forget_opened(self, keys):
        """Who switches a channel after "mute all" decides about it, so "open again" skips it."""
        if self._opened_before_mute_all is not None:
            self._opened_before_mute_all = (self._opened_before_mute_all - set(keys)) or None

    # ---------- Group level ----------

    def set_group_balance(self, name, balance):
        """Positive: more sub, so the tops get quieter. Negative: less sub."""
        with self.lock:
            group = self.groups[name]
            channels = [self.amps.channel(channel) for channel in group["kanaele"]]
            kinds = {amp.is_sub[index] for amp, index in channels if amp}
            if len(kinds) < 2:
                raise UserError("In dieser Gruppe gibt es nicht Top und Sub")
            balance = _limited(balance, *_BALANCE_RANGE)
            self._set_group_level(name, group["gain"], balance, "Top/Sub", balance)

    def _group_levels(self, group, target):
        """Return (values, base levels, {amplifier that cannot get so loud: missing dB})."""
        values = {}
        base_levels = dict(group["basis"])
        missing = {}
        for channel in group["kanaele"]:
            amp, index = self.amps.channel(channel)
            name = f"gain/{index}"
            if not amp or name not in amp.current:
                continue
            current = amp.wanted.get(name, amp.current[name])
            base = current - self.amps.level_offset(group, channel)
            base = base_levels.setdefault(channel, base)
            level = base + self.amps.level_offset(target, channel)
            # Below the lowest level nothing is lost: the base level brings the balance back
            excess = level - amp.highest_level(name)
            if excess > _ROUNDING_DB:
                missing[amp] = max(excess, missing.get(amp, 0))
            values[(amp_id(amp), name)] = level
        return values, base_levels, missing

    def set_group_gain(self, name, gain):
        """As loud as possible if an amplifier cannot get so loud, so that the balance stays."""
        with self.lock:
            group = self.groups[name]
            gain = _limited(gain, *_GAIN_RANGE)
            balance = group.get("balance", 0.0)
            _, _, missing = self._group_levels(group, {**group, "gain": gain})
            if not missing or gain <= group["gain"]:
                self._set_group_level(name, gain, balance, "Pegel", gain)
                return
            possible = (gain - max(missing.values()) + _ROUNDING_DB) / _LEVEL_STEP_DB
            highest = max(group["gain"], round(math.floor(possible) * _LEVEL_STEP_DB, 1))
            if highest > group["gain"]:
                self._set_group_level(name, highest, balance, "Pegel", highest)
            raise UserError(self._describe_limit(name, highest, missing))

    @staticmethod
    def _describe_limit(name, gain, missing):
        largest = max(missing.values())
        # Only these stop the group, the others could still get a bit louder
        stopping = [amp for amp, db in missing.items() if largest - db <= _LEVEL_STEP_DB]
        names = ", ".join(sorted({amp.display_name() for amp in stopping}))
        verb = "ist" if len(stopping) == 1 else "sind"
        return (
            f"Mehr geht nicht, {name} steht auf {signed_decibels(gain)}: {names} {verb} am Anschlag"
        )

    def _set_group_level(self, name, gain, balance, title, shown_value):
        group = self.groups[name]
        target = {**group, "gain": gain, "balance": balance}
        values, base_levels, _ = self._group_levels(group, target)
        is_new = self._record(values, f"Gruppe {name} {title}", can_merge=True)
        group.update(gain=gain, balance=balance, basis=base_levels)
        faults = self._send(values)
        self.log(f"{name}: {title} {signed_decibels(shown_value)}", replace=not is_new)
        _raise_faults(faults)

    # ---------- Group EQ ----------

    def _change_band(self, group, request):
        index = int(request["band"])
        if not 0 <= index < GROUP_EQ_BANDS:
            raise ValueError("Band gibt es nicht")
        band = group[group["seite"]][index]
        for key, (low, high, digits) in _BAND_RANGES.items():
            if key in request:
                band[key] = _limited(request[key], low, high, digits)
        values = (
            f"{decimal(band['hz'], 0)} Hz, {signed_decibels(band['db'])}, Güte {decimal(band['q'])}"
        )
        return f"EQ {group['seite']} Band {index + 1}: {values}"

    def _change_eq(self, group, request):
        """Apply one action of the EQ page. Returns the text for the log."""
        side = group["seite"]
        if "band" in request:
            return self._change_band(group, request)
        if request.get("seite") in ("A", "B"):
            group["seite"] = request["seite"]
            return f"EQ auf Seite {request['seite']}"
        if "ein" in request:
            group["ein"] = bool(request["ein"])
            return "EQ " + ("ein" if group["ein"] else "aus")
        if request.get("kopie"):
            other = "B" if side == "A" else "A"
            group[other] = copy.deepcopy(group[side])
            return f"EQ Seite {side} nach {other} kopiert"
        if request.get("flach"):
            group[side] = flat_eq()
            return f"EQ Seite {side} auf flach"
        raise UserError("unbekannte EQ-Aktion")

    def change_group_eq(self, name, request):
        """request: {"band", "hz", "db", "q"}, {"seite"}, {"ein"}, {"kopie"} or {"flach"}"""
        with self.lock:
            groups = copy.deepcopy(self.groups)
            group = groups[name]
            text = self._change_eq(group, request)
            group["eq_benutzt"] = True
            values = {}
            for other in self.amps.groups_sharing_eq(name, groups):
                if other != name:
                    copy_eq(group, groups[other])
                values.update(self.amps.eq_values(groups[other]))
            self.amps.note_sent_eq(values)
            action = request.get("band", sorted(request)[0])
            key = f"eq {name} {action}"
            is_new = self._record(values, f"Gruppe {name} EQ", key=key, can_merge=True)
            self.groups = groups
            faults = self._send(values)
            self.log(f"{name}: {text}", replace=not is_new and "band" in request)
        _raise_faults(faults)

    def enable_input_eq(self, name):
        """Switch on bypassed input EQs of the CVRs, otherwise the group EQ has no effect there."""
        with self.lock:
            places = self.amps.group_eq_places(self.groups[name])
            values = {
                (id_, f"einaus/{place}"): 0
                for id_, place in places
                if self.amps[id_].current.get(f"einaus/{place}")
            }
            if not values:
                raise UserError("Der Eingangs-EQ ist hier schon eingeschaltet")
            self._record(values, f"Gruppe {name} Eingangs-EQ ein")
            faults = self._send(values)
            self.log(f"{name}: Eingangs-EQ eingeschaltet ({len(values)} Eingänge)")
        _raise_faults(faults)

    def send_eq_again(self):
        """Send the group EQ to all channels, for example after a preset change."""
        with self.lock:
            self.amps.align_shared_eq(self.groups)
            values = {}
            for group in self.groups.values():
                if group["eq_benutzt"]:
                    values.update(self.amps.eq_values(group))
            self.amps.note_sent_eq(values)
            for amp in self.amps.values():
                # Nothing can be sent to an amplifier that is still being read, so offer it again
                amp.needs_group_eq = amp.needs_group_eq and not amp.current
            faults = self._send(values)
            self.log("Gruppen-EQ neu gesendet")
        _raise_faults(faults)

    def amp_was_read(self, amp):
        """First reading of an amplifier. Its groups get back the EQ of the last run, also if the
        amplifier does not have it any more. Then the page offers to send it."""
        with self.lock:
            had_group_eq = self._eq_memory.recall_amp(amp_id(amp)) is not None
            self._eq_memory.mark_as_read(amp_id(amp))
            own_groups = {
                name: group
                for name, group in self.groups.items()
                if set(group["kanaele"]) & set(channel_ids(amp))
            }
            for name, group in own_groups.items() if had_group_eq else ():
                remembered = self._eq_memory.recall_group(name)
                if remembered and not group["eq_benutzt"]:
                    copy_eq(remembered, group)
                    self.log(f"{name}: Gruppen-EQ vom letzten Mal übernommen")
            self.mark_missing_eq()
            self._recall_mutes(amp)
            self._mute_newcomer(amp)

    def _mute_newcomer(self, amp):
        """ "All muted" also holds for an amplifier that was off or not found yet."""
        if not self._is_all_muted:
            return
        names = [name for name in amp.mute_names() if amp.wanted_or_current(name) == 0]
        if names:
            self._opened_before_mute_all = {
                *(self._opened_before_mute_all or ()),
                *((amp_id(amp), name) for name in names),
            }
            self._set_wanted_values({(amp_id(amp), name): 1 for name in names})
            self._show_change(amp, "„Alles stumm“ gilt noch, Ausgänge stummgeschaltet")

    def _recall_mutes(self, amp):
        """Keep "open again" possible for outputs that are still muted as we left them."""
        id_ = amp_id(amp)
        mutes = self._mute_memory.take_mutes(id_, amp)
        forgotten = {
            key
            for key in self._opened_before_mute_all or ()
            if key[0] == id_ and key[1] not in mutes and key[1] not in amp.wanted
        }
        if forgotten:
            self._forget_opened(forgotten)
        with amp.lock:
            for name in mutes:
                amp.wanted.setdefault(name, 1)
                amp.confirmed.setdefault(name, 1)

    def mark_missing_eq(self):
        """The page offers to send the group EQ to amplifiers that have another one."""
        for group in self.groups.values():
            for id_, place in self.amps.group_eq_places(group) if group["eq_benutzt"] else ():
                amp = self.amps[id_]
                is_known = amp.current and not amp.is_eq_changed_outside
                if is_known and not self.amps.wants_eq_of(group, id_, place):
                    amp.needs_group_eq = True

    def _send_shown_eq(self, old_groups, restored, *, adds_to_undo=False):
        """After undo or a saved state some groups show another EQ, also for amplifiers that got
        nothing from it. Who has no group EQ at all gets nothing by itself, the page offers it.
        restored: {(amp id, value name): value}, what these amplifiers got is right already.
        adds_to_undo: the newest undo step also takes back what is sent here.
        """
        restored_ids = {id_ for id_, name in restored if name.startswith("eq")}
        values = {}
        keys = ("kanaele", *EQ_FIELDS)
        shown = [[group[key] for key in keys] for group in old_groups.values()]
        for group in self.groups.values():
            if [group[key] for key in keys] in shown:
                continue  # Perhaps with another name
            others = {
                (id_, place)
                for id_, place in self.amps.group_eq_places(group)
                if not self.amps.wants_eq_of(group, id_, place)
                and id_ not in restored_ids
                and self.amps.has_group_eq(id_, place)
            }
            group_values = self.amps.eq_values(group).items()
            values.update(
                {(i, n): v for (i, n), v in group_values if (i, int(n.split("/")[1])) in others}
            )
        newest = self.history.steps[-1] if adds_to_undo else None
        if newest:
            newest.values = {**self._wanted_values(values), **newest.values}
        faults = self._send(values)
        self.mark_missing_eq()
        return faults

    # ---------- Changes made at the amplifier ----------

    def adopt_change(self, amp, name, old_value, new_value):
        """Somebody changed a value at the amplifier: adopt it and move the group along."""
        with self.lock:
            if old_value is None or new_value is None or amp.wanted.get(name) != old_value:
                return
            kind, index = name.split("/")[:2]
            key = f"Gerät {amp_id(amp)} {'EQ' if kind.startswith('eq') else name}"
            place = f"{amp.display_name()} {describe_place(amp, name)}"
            text = f"Änderung am Gerät, {place} {describe_value(name, new_value)}"
            is_new = self._record([(amp_id(amp), name)], text, key=key, can_merge=True)
            if kind == "gain":
                channel = channel_id(amp, index)
                for group in self.groups.values():
                    if channel in group["basis"]:
                        offset = self.amps.level_offset(group, channel)
                        group["basis"][channel] = new_value - offset
            self._adopt_value(amp, name, old_value, new_value)
            self._forget_opened([(amp_id(amp), name)])
            if kind.startswith("eq"):
                amp.is_eq_changed_outside = True
            self._report_change(amp, name, new_value, replace=not is_new)

    @staticmethod
    def _adopt_value(amp, name, old_value, new_value):
        kind = name.split("/")[0]
        with amp.lock:
            amp.wanted[name] = new_value
            amp.confirmed[name] = new_value
            # On exit the manual change stays, but the bands of the group EQ are cleared
            if name not in amp.initial or kind.startswith("eq"):
                return
            if kind == "gain":
                # Never louder than before the program. Also an amplifier that was started again or
                # loaded the same preset once more looks like a change by hand
                change = min(0, new_value - old_value)
                amp.initial[name] = max(amp.RANGES[kind][0], amp.initial[name] + change)
            else:
                amp.initial[name] = new_value

    def _report_change(self, amp, name, value, *, replace):
        change = f"{describe_place(amp, name)} {describe_value(name, value)}"
        place = "Im Setup" if amp.is_live_in_setup else "Am Gerät"
        self._show_change(amp, f"{place} geändert: {change}", replace=replace)

    def report_insisting(self, amp, names):
        """After an interruption the amplifier was louder than wanted, see ObservedAmp."""
        wanted = [
            f"{describe_place(amp, name)} {describe_value(name, amp.wanted[name])}"
            for name in names
        ]
        text = "Nach Unterbrechung wieder wie eingestellt: " + ", ".join(wanted)
        self._show_change(amp, text)

    def _show_change(self, amp, text, *, replace=False):
        amp.outside_change = (text, time.perf_counter())
        self.log(f"{amp.display_name()}: {text}", replace=replace)

    # ---------- Undo ----------

    def _values_before(self, step):
        """{(amp id, name): value}, without what the amplifier does not have any more."""
        return {
            (id_, name): value
            for (id_, name), value in step.values.items()
            if self.amps[id_].accepts(name, value)
        }

    def _find_risky_changes(self, values):
        """values: {(amp id, name): new value}. What opens or gets much louder, as lines."""
        current = self._wanted_values(values)
        changes_by_amp = {}
        for (id_, name), new in values.items():
            old = current.get((id_, name))
            if old is not None and is_risky(name, old, new):
                changes_by_amp.setdefault(self.amps[id_], {})[name] = (old, new)
        return describe_changes(changes_by_amp.items())

    def _describe_undo(self):
        """What the undo button would take back now. The page asks before "fragen" happens."""
        if not self.history.steps:
            return None
        step = self.history.steps[-1]
        questions = self._find_risky_changes(self._values_before(step))
        return {"nr": step.number, "text": step.text, "fragen": questions}

    def undo(self, number, agreed):
        """Take back the newest step. All devices share the steps, so it must still be the one that
        the user saw. agreed: the "fragen" the user has confirmed. Returns the text of the step."""
        with self.lock:
            newest = self._describe_undo()
            if not newest:
                raise UserError("nichts zum Zurücknehmen")
            if newest["nr"] != number or not set(newest["fragen"]) <= set(agreed):
                raise UserError(
                    f"Inzwischen hat sich etwas geändert, zuletzt: {newest['text']}. "
                    "Bitte noch einmal auf „Rückgängig“ drücken"
                )
            faults = self._restore_step(self.history.steps.pop())
        _raise_faults(faults)
        return newest["text"]

    def _restore_step(self, step):
        self._opened_before_mute_all = step.opened_before_mute_all
        old_groups, self.groups = self.groups, step.groups
        values = self._values_before(step)
        faults = self._send(values) + self._send_shown_eq(old_groups, values)
        self._save_groups()
        self.log(f"Zurückgenommen: {step.text}")
        return faults

    def _describe_louder_after_reset(self):
        """Open outputs that get much louder if everything is taken back at the end."""
        values = {}
        for id_, amp in self.amps.items():
            before = amp.values_to_take_back()
            for name, value in before.items():
                mute = f"mute/{name.split('/')[1]}"
                is_open = not before.get(mute, amp.wanted_or_current(mute))
                if name.startswith("gain") and is_open:
                    values[(id_, name)] = value
        return self._find_risky_changes(values)

    # ---------- Groups ----------

    def _load_groups(self):
        try:
            with open(self._groups_path, encoding="utf-8") as file:
                selection = json.load(file)
            check_selection(selection)
            groups = {name: new_group(ids) for name, ids in selection.items()}
        except FileNotFoundError:
            groups = {}  # First start
        except (OSError, ValueError, UserError):
            groups = {}
            with contextlib.suppress(OSError):  # The start is more important
                hide_file(self._groups_path)
            self.log("Gruppen nicht lesbar. Die Datei liegt als gruppen.json….alt im Datenordner")
        return groups or {_DEFAULT_GROUP: new_group()}

    def _save_groups(self):
        channels = {name: group["kanaele"] for name, group in self.groups.items()}
        write_json(self._groups_path, channels, indent=1)
        members = {channel for ids in channels.values() for channel in ids}
        candidates = dict.fromkeys([*self._left_out, *self.amps.all_channels()])
        self._left_out = [channel for channel in candidates if channel not in members]
        write_json(self._left_out_path, self._left_out)

    def set_groups(self, selection):
        """selection: {group name: [channel ids]}"""
        check_selection(selection)
        with self.lock:
            groups, values = regroup(self.amps, self.groups, selection)
            self._record(values, "Kanäle auf Gruppen verteilt")
            self.groups = groups
            faults = self._send(values)
            self._save_groups()
            sizes = (f"{name} ({len(group['kanaele'])})" for name, group in groups.items())
            self.log("Gruppen: " + ", ".join(sizes))
        _raise_faults(faults)

    def rename_group(self, old_name, new_name):
        with self.lock:
            new_name = new_name.strip()
            groups = rename(self.groups, old_name, new_name)
            self._record({}, f"Gruppe {old_name} umbenannt")
            self.groups = groups
            self._save_groups()
            self.log(f"Gruppe umbenannt: {old_name} → {new_name}")

    # ---------- Saved states ----------

    def save_state(self, name):
        with self.lock:
            stored_name = self.saved_states.save(name, self.groups, self.amps)
            self.log("Stand gespeichert: " + stored_name)

    def compare_state(self, name):
        """German lines describing what loading this state would change."""
        return self.saved_states.compare(name, self.amps).lines

    def load_state(self, name, shown_lines):
        """shown_lines: what the user has seen from compare_state(). If it is different now, for
        example because somebody muted everything meanwhile, nothing is loaded.

        Returns the lines that the user has to see first, or None.
        """
        with self.lock:
            state = self.saved_states.compare(name, self.amps)
            if state.lines != shown_lines:
                return state.lines
            old_groups, groups = self.groups, state.groups
            left = keep_new_channels(self.amps, old_groups, groups, state.known_ids)
            values = {**left, **state.values}
            self._record(values, f"Stand {name} geladen", can_merge=True)
            self.groups = groups
            self._replace_recalled_eq(old_groups)
            faults = self._send(values) + self._send_shown_eq(old_groups, {}, adds_to_undo=True)
            self._forget_left_out(state.compared_ids)
            self._save_groups()
            self.log(f"Stand geladen: {name} ({len(values)} Werte)")
        _raise_faults(faults)
        return None

    def _replace_recalled_eq(self, old_groups):
        """The EQ of the saved state counts, not the one of the last run. Amplifiers that are read
        later can still have that one, and then the page has to offer the right one."""
        was_used = self._eq_memory.forget_groups()
        if was_used or any(group["eq_benutzt"] for group in old_groups.values()):
            for group in self.groups.values():
                group["eq_benutzt"] = True

    def _forget_left_out(self, compared_ids):
        """Base levels of the saved state only fit to levels that are wanted here. Otherwise the
        next step of the group would make them jump. It starts from the present level then."""

        def is_wanted(channel):
            amp, index = self.amps.channel(channel)
            return amp and amp_id(amp) in compared_ids and f"gain/{index}" in amp.wanted

        for group in self.groups.values():
            group["basis"] = {c: level for c, level in group["basis"].items() if is_wanted(c)}

    def describe(self):
        """Part "regie" of the answer to /stand."""
        with self.lock:
            return {
                "gruppen": copy.deepcopy(self.groups),
                "log": self.journal.recent(),
                "zurueck": len(self.history.steps),
                "rueckgaengig": self._describe_undo(),
                "ende_lauter": self._describe_louder_after_reset(),
                "staende": self.saved_states.names(),
                "sperre": self.keeps_own_values,
                "alles_stumm": self._opened_before_mute_all is not None,
            }
