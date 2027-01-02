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
from ..storage import write_json
from .eq_memory import EqMemory
from .groups import (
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
from .regrouping import check_selection, regroup, rename
from .saved_states import SavedStates

_DEFAULT_GROUP = "Alle"
_GAIN_RANGE = (-60, 20)
_BALANCE_RANGE = (-12, 12)
_ROUNDING_DB = 0.05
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
        self._groups_path = os.path.join(folder, "gruppen.json")
        self.groups = self._load_groups()
        self._eq_memory = EqMemory(os.path.join(folder, "gruppen_eq.json"))

    # ---------- Amplifiers ----------

    def add_amp(self, amp):
        """New amplifiers join the default group as long as it is the only one."""
        with self.lock:
            self.amps[amp_id(amp)] = amp
            amp.controller = self
            amp.remembered_eq = self._eq_memory.recall_amp(amp_id(amp))
            if list(self.groups) == [_DEFAULT_GROUP]:
                channels = self.groups[_DEFAULT_GROUP]["kanaele"]
                channels += [channel for channel in channel_ids(amp) if channel not in channels]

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
            for group in self.groups.values():
                forget_base_levels(group, amp)
            self.history.forget_amp(amp_id(amp))
            self.log(f"{amp.display_name()}: anderes Preset geladen ({amp.preset})")

    # ---------- Helpers ----------

    def log(self, text, *, replace=False):
        with self.lock:
            self.journal.add(text, replace=replace)

    def write_files(self, *, now=False):
        """Called every second and at the end."""
        with self.lock:
            self.journal.write(now=now)
            self._eq_memory.store(self.groups, self.amps)
            self._mute_memory.store(self._opened_before_mute_all, self.amps)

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
        faults = []
        for (id_, name), value in values.items():
            amp = self.amps.get(id_)
            fault = amp.set_wanted(name, value) if amp else "Endstufe fehlt"
            if fault:
                faults.append(f"{id_}: {fault}")
        return faults

    def _wanted_values(self, keys):
        """Current wanted values; what was never set counts as it is in the amplifier."""
        values = {}
        for id_, name in keys:
            amp = self.amps.get(id_)
            value = amp.wanted.get(name, amp.current.get(name)) if amp else None
            if value is not None:
                values[(id_, name)] = value
        return values

    def _create_step(self, label, *, can_merge=False, groups=None):
        return Step(
            label=label,
            can_merge=can_merge,
            groups=copy.deepcopy(self.groups if groups is None else groups),
            opened_before_mute_all=copy.copy(self._opened_before_mute_all),
        )

    def _record(self, keys, label, *, can_merge=False, groups=None):
        """Call before a change. Returns False if it continues the last undo step."""
        step = self._create_step(label, can_merge=can_merge, groups=groups)
        return self.history.record(step, self._wanted_values(keys))

    # ---------- Single values ----------

    def set_value(self, id_, name, value):
        """Level or mute of one channel. name: "gain/0", "mute/0" ..."""
        with self.lock:
            amp = self.amps[id_]
            earlier_steps = self.history.snapshot()
            is_new = self._record([(id_, name)], f"{id_} {name}", can_merge=True)
            fault = amp.set_wanted(name, value)
            if fault:
                self.history.steps = earlier_steps
                raise UserError(fault)
            self._forget_opened([(id_, name)])
            if name.startswith("gain"):
                self._move_base_level(f"{id_}/{name.split('/')[1]}", amp.wanted[name])
            self.log(f"{amp.display_name()} {name} = {amp.wanted[name]:g}", replace=not is_new)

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
            self._record(values, f"mute {name}")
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
            self._record(values, "alles stumm")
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
            self._record(values, "alles stumm")
            self._opened_before_mute_all = None
            faults = self._send(values)
            self.log("Alles wieder wie vor „Alles stumm“")
        _raise_faults(faults)

    def _forget_opened(self, keys):
        """Who switches a channel after "mute all" decides about it, so "open again" skips it."""
        if self._opened_before_mute_all is not None:
            self._opened_before_mute_all = (self._opened_before_mute_all - set(keys)) or None

    # ---------- Group level ----------

    def set_group_gain(self, name, gain):
        with self.lock:
            group = self.groups[name]
            gain = _limited(gain, *_GAIN_RANGE)
            self._set_group_level(name, gain, group.get("balance", 0.0), "Gruppenpegel", gain)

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
        """Return (values, base levels, names of amplifiers that cannot get so loud)."""
        values = {}
        base_levels = dict(group["basis"])
        limited = set()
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
            if level > amp.highest_level(name) + _ROUNDING_DB:
                limited.add(amp.display_name())
            values[(amp_id(amp), name)] = level
        return values, base_levels, limited

    def _set_group_level(self, name, gain, balance, title, shown_value):
        group = self.groups[name]
        target = {**group, "gain": gain, "balance": balance}
        values, base_levels, limited = self._group_levels(group, target)
        if limited and gain > group["gain"]:
            raise UserError(
                f"Gruppe bleibt bei {group['gain']:+.1f} dB: {', '.join(sorted(limited))} "
                "ist am Anschlag, sonst verschiebt sich die Balance"
            )
        is_new = self._record(values, f"{title} {name}", can_merge=True)
        group.update(gain=gain, balance=balance, basis=base_levels)
        faults = self._send(values)
        self.log(f"{name}: {title} {shown_value:+.1f} dB", replace=not is_new)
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
        values = f"{band['hz']:g} Hz, {band['db']:+.1f} dB, Q {band['q']:g}"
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
            action = request.get("band", sorted(request)[0])
            is_new = self._record(values, f"eq {name} {action}", can_merge=True)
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
            self._record(values, "eingang ein")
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
            for amp in self.amps.values():
                amp.needs_group_eq = False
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
            self._mark_missing_eq()
            self._recall_mutes(amp)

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

    def _mark_missing_eq(self):
        """The page offers to send the group EQ to amplifiers that do not have it yet."""
        for group in self.groups.values():
            has_eq = group["ein"] and any(band["db"] for band in group[group["seite"]])
            for id_, _ in self.amps.group_eq_places(group) if has_eq else ():
                amp = self.amps[id_]
                if amp.current and not any(name.startswith("eqdb") for name in amp.wanted):
                    amp.needs_group_eq = True

    # ---------- Changes made at the amplifier ----------

    def adopt_change(self, amp, name, old_value, new_value):
        """Somebody changed a value at the amplifier: adopt it and move the group along."""
        with self.lock:
            if old_value is None or new_value is None or amp.wanted.get(name) != old_value:
                return
            kind, index = name.split("/")[:2]
            subject = "EQ" if kind.startswith("eq") else name
            label = f"Änderung am Gerät {amp_id(amp)} {subject}"
            is_new = self._record([(amp_id(amp), name)], label, can_merge=True)
            if kind == "gain":
                channel = channel_id(amp, index)
                for group in self.groups.values():
                    if channel in group["basis"]:
                        group["basis"][channel] += new_value - old_value
            self._adopt_value(amp, name, old_value, new_value)
            if kind.startswith("eq"):
                amp.is_eq_changed_outside = True
            self._report_change(amp, kind, int(index), new_value, replace=not is_new)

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
                low, high, _ = amp.RANGES[kind]
                amp.initial[name] = min(high, max(low, amp.initial[name] + new_value - old_value))
            else:
                amp.initial[name] = new_value

    def _report_change(self, amp, kind, index, value, *, replace):
        if kind.startswith("eq"):
            text = "Eingangs-EQ geändert"
        elif kind == "gain":
            text = f"Pegel {value:.1f} dB"
        elif kind == "einaus":
            text = "Eingangs-EQ " + ("aus" if value else "ein")
        else:
            text = "stumm" if value else "offen"
        is_input = amp.amp_type == "CVR" and kind.startswith(("eq", "einaus"))
        channel = f"{'Eingang' if is_input else 'Kanal'} {index + 1}"
        place = "im Setup" if amp.is_live_in_setup else "am Gerät"
        headline = place[0].upper() + place[1:]
        amp.outside_change = (f"{headline} geändert: {channel} {text}", time.perf_counter())
        self.log(f"{amp.display_name()} {channel} {place} geändert: {text}", replace=replace)

    # ---------- Undo ----------

    def undo(self):
        with self.lock:
            if not self.history.steps:
                raise UserError("nichts zum Zurücknehmen")
            step = self.history.steps.pop()
            faults = self._restore_step(step)
        _raise_faults(faults)

    def _restore_step(self, step):
        self._opened_before_mute_all = step.opened_before_mute_all
        self.groups = step.groups
        faults = self._send(
            {
                (id_, name): v
                for (id_, name), v in step.values.items()
                if name in self.amps[id_].current
            }
        )
        self._save_groups()
        self.log(f"Zurückgenommen: {step.label}")
        return faults

    # ---------- Groups ----------

    def _load_groups(self):
        try:
            with open(self._groups_path, encoding="utf-8") as file:
                groups = {name: new_group(ids) for name, ids in json.load(file).items()}
        except (OSError, ValueError, AttributeError, TypeError):
            groups = {}  # First start or damaged file
        return groups or {_DEFAULT_GROUP: new_group()}

    def _save_groups(self):
        channels = {name: group["kanaele"] for name, group in self.groups.items()}
        write_json(self._groups_path, channels, indent=1)

    def set_groups(self, selection):
        """selection: {group name: [channel ids]}"""
        check_selection(selection)
        with self.lock:
            groups, values = regroup(self.amps, self.groups, selection)
            self._record(values, "Gruppen")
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
            self._record({}, "Gruppe umbenannt")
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
        lines, _, _ = self.saved_states.compare(name, self.amps)
        return lines

    def load_state(self, name):
        with self.lock:
            _, values, groups = self.saved_states.compare(name, self.amps)
            self._record(values, f"Stand {name}", can_merge=True)
            self.groups = groups
            faults = self._send(values)
            self._save_groups()
            self.log(f"Stand geladen: {name} ({len(values)} Werte)")
        _raise_faults(faults)

    def describe(self):
        """Part "regie" of the answer to /stand."""
        with self.lock:
            return {
                "gruppen": copy.deepcopy(self.groups),
                "log": self.journal.recent(),
                "zurueck": len(self.history.steps),
                "staende": self.saved_states.names(),
                "sperre": self.keeps_own_values,
                "alles_stumm": self._opened_before_mute_all is not None,
            }
