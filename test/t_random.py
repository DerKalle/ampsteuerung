# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Random actions of users and random events, compared with a simple model of what must happen.

    python3 t_random.py [--seed 1] [--count 60] [--amp CVR|IPD] [--log]

Every sequence has its own seed. A failing one is shortened and printed, so that it can be
repeated with --seed N --count 1. The default seeds are always the same.
"""

import argparse
import copy
import json
import random
import tempfile
import traceback
from unittest import mock

from checks import check, finish
from random_amps import TOLERANCE, Crash, CvrBench, IpdBench, RandomNetwork

from ampcontrol.control.controller import Controller
from ampcontrol.errors import NothingChangedError, UserError
from ampcontrol.protocol.backups import AutomaticBackups
from ampcontrol.protocol.cvr.connection import CvrConnection
from ampcontrol.protocol.cvr.observer import observe_cvrs
from ampcontrol.protocol.environment import environment
from ampcontrol.protocol.ipd.observer import POWER_ON_COMMAND, STANDBY_COMMAND
from ampcontrol.server import amp_actions

START = 1_000_000.0
SETTLING_LIMIT_S = 120
NOTICE_S = 2
"""So long a change by hand can stay unseen."""
MAX_PACKETS_PER_SECOND = 900

# ---------- Model ----------


class StopAt:
    """Event that is set at a time of the virtual clock."""

    def __init__(self, network, end):
        self._network = network
        self._end = end

    def is_set(self):
        return self._network.now >= self._end

    def wait(self, seconds):
        self._network.sleep(seconds)
        return self.is_set()


class World:
    """Some amplifiers, the program, its users, and what must be true at any time."""

    def __init__(self, amp_type, seed, log=None):
        rng = random.Random(seed)
        count = rng.choice((1, 2)) if amp_type == "CVR" else 1
        kind = CvrBench if amp_type == "CVR" else IpdBench
        self.type = amp_type
        self.benches = [kind(f"10.0.0.{i + 1}", rng.random()) for i in range(count)]
        self.later = self.benches[1:] if rng.random() < 0.3 else []
        """Amplifiers that are only found after a while."""
        for bench in self.benches:
            bench.ignores_moments = amp_type == "IPD"
        self.network = RandomNetwork(self.benches)
        self.folder = tempfile.mkdtemp(dir=AutomaticBackups.folder)
        self.log = log
        self.faults = []
        self.snapshots = {}  # {id of an undo step: (step, state before it)}
        self.states = {}  # {name of a saved state: {id: mutes}}
        self.stored_preset = None  # (bench, preset, its bands without the group EQ)
        self.reopening = []  # [(time, outputs that "open again" may open)]
        with self.network.installed():
            self.start()

    def note(self, text):
        if self.log is not None:
            self.log.append(f"{self.network.now - START:8.2f} s  {text}")

    def fail(self, text):
        self.note(f"FAULT: {text}")
        self.faults.append(text)

    @property
    def present(self):
        return [bench for bench in self.benches if bench not in self.later]

    def bench_of(self, id_):
        return next(bench for bench in self.benches if bench.id == id_)

    # ---------- Program ----------

    def start(self):
        self.network.is_crashed = False
        self.controller = Controller(self.folder)
        self.snapshots = {}
        for bench in self.present:
            self.connect(bench)
        self._write_regularly(self.controller)

    def _write_regularly(self, controller):
        """Like the recorder does it every second."""
        if controller is self.controller:
            controller.write_files()
            delay = self.network.now - START + 1
            self.network.at(delay, lambda: self._write_regularly(controller))

    def connect(self, bench):
        bench.amp = bench.new_amp(bench.ip)
        # There is no second thread here that could release the amplifier for a job
        bench.amp.released = mock.Mock(wait=lambda _: True)
        self._watch_faults(bench.amp)
        self.controller.add_amp(bench.amp)
        bench.may_open = bench.opened()
        bench.epoch += 1
        bench.touched = set()
        bench.values = bench.read_values()

    def _watch_faults(self, amp):
        """The observers go on after every fault, so it would stay unnoticed."""
        name = "do_round" if amp.amp_type == "CVR" else "_do_step"
        work = getattr(amp, name)

        def watched(*arguments):
            try:
                return work(*arguments)
            except (UserError, OSError):
                raise
            except Exception:
                self.fail("exception in the observer: " + traceback.format_exc()[-700:])
                raise

        setattr(amp, name, watched)

    # What amp_actions needs of server/rig.py

    def find(self, _type, ip):
        return next(bench.amp for bench in self.present if bench.ip == ip)

    def set_name(self, amp, name):
        amp.name = name

    def remember_sent_preset(self, amp, name):
        """Only for the display."""

    def forget_sent_preset(self, amp):
        """Only for the display."""

    def sent_preset_name(self, _amp):
        return ""

    # ---------- Time ----------

    def _observe_until(self, end):
        """Returns False if the program crashed."""
        network = self.network
        try:
            if self.type == "CVR":
                connection = CvrConnection(45454, 45455)
                stop = StopAt(network, end)
                observe_cvrs(lambda: [b.amp for b in self.present], lambda: connection, stop)
            else:
                amp = self.benches[0].amp
                amp.is_ended = False
                network.at(end - START, lambda: setattr(amp, "is_ended", True))
                amp.run()
        except Crash:
            self.restart_program()
            return False
        return True

    def observe(self, seconds):
        end = self.network.now + seconds
        while self.network.now < end and not self._observe_until(end):
            pass

    def restart_program(self):
        ends = [start for start, _ in self.reopening[1:]] + [self.network.now]
        recent = [
            outputs
            for (_, outputs), end in zip(self.reopening, ends)
            if end > self.network.now - 1.2
        ]
        members = self._list_members()
        for bench, place in self.group_places():
            if bench.eq[place] != "foreign" and not self.compare_eq(bench, place)[2]:
                bench.eq[place] = "older"
        self.start()
        if members != self._list_members():
            self.fail(f"groups after the restart: {self._list_members()}, before: {members}")
        # What was decided in the last second may not be in the file yet
        self.set_reopening(set().union(*recent))

    def _list_members(self):
        return {name: group["kanaele"] for name, group in self.controller.groups.items()}

    # ---------- Model ----------

    def set_reopening(self, outputs):
        self.reopening = [*self.reopening[-20:], (self.network.now, set(outputs))]

    @property
    def may_reopen(self):
        return self.reopening[-1][1] if self.reopening else set()

    def forget_reopening(self, outputs):
        if self.may_reopen & set(outputs):
            self.set_reopening(self.may_reopen - set(outputs))

    def snapshot(self):
        return {
            "time": self.network.now,
            "values": {bench.id: bench.known_values() for bench in self.present},
            "groups": copy.deepcopy(self.controller.groups),
            "presets": {bench.id: bench.preset_count for bench in self.benches},
            "epochs": {bench.id: bench.epoch for bench in self.benches},
            "eq": {bench.id: dict(bench.eq) for bench in self.benches},
            "reopening": set(self.may_reopen),
        }

    def group_places(self, names=None):
        """Inputs that belong to groups: [(bench, place)]"""
        groups = self.controller.groups
        places = [
            place
            for name in (groups if names is None else names)
            for place in self.controller.amps.group_eq_places(groups[name])
        ]
        return [(self.bench_of(id_), place) for id_, place in places]

    def mark_eq_sent(self, places):
        for bench, place in places:
            if bench.is_noticed():
                # A change by hand that is not read yet is adopted afterwards, and the page says so
                bench.eq[place] = "foreign" if bench.has_unread_values("eq") else "ok"
            elif bench.amp.current:
                bench.eq[place] = "missing"
        for bench in self.present:
            if not bench.amp.current:  # Its inputs are not known, so nothing can be sent there
                bench.eq = {p: "older" if eq == "ok" else eq for p, eq in bench.eq.items()}

    def another_preset(self, bench):
        bench.rebase()
        bench.preset_count += 1
        bench.eq = dict.fromkeys(range(bench.outputs), "missing")
        self.forget_reopening({(bench.id, f"mute/{c}") for c in range(bench.outputs)})

    # ---------- Rules ----------

    def check_now(self):
        """What must be true at any moment."""
        self._check_packets()
        for bench in self.present:
            bench.follow_untouched()
            json.dumps(bench.amp.describe(), allow_nan=False)
        json.dumps(self.controller.describe(), allow_nan=False)
        for name, group in self.controller.groups.items():
            for channel, base in group["basis"].items():
                self._check_base_level(name, group, channel, base)

    def _check_packets(self):
        for bench in self.benches:
            for fault in bench.faults + bench.simulator.violations:
                self.fail(str(fault))
            bench.faults = []

    def _check_base_level(self, name, group, channel, base):
        amps = self.controller.amps
        amp, index = amps.channel(channel)
        value = f"gain/{index}"
        if not amp or amp.current.get(value) is None:
            return
        level = base + amps.level_offset(group, channel)
        lowest = amp.RANGES["gain"][0]
        expected = min(amp.highest_level(value), max(lowest, level))
        shown = amp.wanted_or_current(value)
        if shown > lowest and abs(expected - shown) > 2 * TOLERANCE:
            self.fail(f"base level of {channel} in {name}: {expected:g} instead of {shown:g}")

    def is_calm(self):
        for bench in self.present:
            amp = bench.amp
            if bench.is_missing:
                continue
            is_busy = amp.is_preparing_standby or amp.power_on_time is not None or amp.fault
            if is_busy or not amp.is_ready or amp.pending_names() or self.differences(bench):
                return False
        return True

    def differences(self, bench):
        """{name: (shown, in the amplifier)}"""
        amp, expected = bench.amp, bench.expected()
        shown = {name: amp.current.get(name) for name in expected}
        if set(shown) != set(amp.current):
            return {"names": (sorted(amp.current), sorted(expected))}
        return {
            name: (shown[name], value)
            for name, value in expected.items()
            if not amp.is_same(name, shown[name], value)
        }

    def rest(self):
        """Wait until nothing changes any more, and compare everything."""
        network = self.network
        loss, lateness = network.loss, network.lateness
        network.loss = network.lateness = 0
        end = network.now + SETTLING_LIMIT_S
        calm_rounds = 0
        while calm_rounds < 4 and network.now < end:
            writes = [bench.writes for bench in self.benches]
            self.observe(1)
            self._send_given_up()
            is_silent = writes == [bench.writes for bench in self.benches]
            calm_rounds = calm_rounds + 1 if is_silent and self.is_calm() else 0
        if calm_rounds < 4:
            self._explain_unrest()
        else:
            self.check_now()
            for bench in self.present:
                if not bench.is_missing:
                    self._check_at_rest(bench)
        network.loss, network.lateness = loss, lateness

    def _explain_unrest(self):
        for bench in self.present:
            state = bench.amp.describe()
            details = state["warten"], state["fehler"], self.differences(bench)
            self.fail(f"{bench.id} does not come to rest: {details}")

    def _send_given_up(self):
        for bench in self.present:
            amp = bench.amp
            for name, text in amp.describe()["warten"].items():
                if "(8." not in text or bench.is_missing:
                    continue
                if not (name.startswith("mute") and amp.wanted[name]):
                    amp.send_again(name, amp.wanted[name])  # Mutes are never given up

    def _check_at_rest(self, bench):
        for channel in bench.opened_while_muting:
            if bench.amp.wanted.get(f"mute/{channel}") == 0:  # Adopted as a change by hand
                bench.may_open[channel] = True
        bench.opened_while_muting.clear()
        for channel, is_open in enumerate(bench.opened()):
            if is_open and not bench.may_open[channel] and not bench.simulator.is_standby:
                self.fail(f"{bench.id} output {channel} is open, but must be muted")
        if bench.is_unclear:
            bench.accept_as_it_is()
            return
        if self.type == "IPD" and bench.simulator.is_standby:
            return  # It gets everything once it is switched on
        for place in range(bench.outputs):
            self._check_eq(bench, place)

    def _expected_eq(self, bench, place):
        for group in self.controller.groups.values():
            places = self.controller.amps.group_eq_places(group)
            if group["eq_benutzt"] and group["ein"] and (bench.id, place) in places:
                return [band for band in group[group["seite"]] if band["db"]]
        return []

    def compare_eq(self, bench, place):
        """(bands found in the amplifier, bands of the group EQ, whether both are the same)"""
        found = [band for (p, _), band in bench.foreign_bands().items() if p == place]
        expected = self._expected_eq(bench, place)
        all_found = all(any(bench.is_same_band(b, f) for f in found) for b in expected)
        return found, expected, all_found and len(found) == len(expected)

    def _wants_group_eq(self, bench, place):
        """Whether the levels that the program sends are the ones of the group EQ."""
        names = [f"eqdb/{place}/{index}" for index in range(4)]
        wanted = sorted(bench.amp.wanted_or_current(name) or 0 for name in names)
        expected = [band["db"] for band in self._expected_eq(bench, place)]
        return wanted == sorted([*expected, *[0] * (4 - len(expected))])

    def _check_eq(self, bench, place):
        found, expected, is_same = self.compare_eq(bench, place)
        if is_same:
            return
        where = f"{bench.id} input {place}"
        state = bench.eq[place]
        if state in ("foreign", "older"):
            if len(found) > 4:
                self.fail(f"{where}: {len(found)} bands of the group EQ")
            if state == "older" and not bench.says_eq_differs():
                self.fail(f"{where}: the page does not say that the group EQ is older")
            return
        if state == "missing" and expected and not bench.says_eq_differs():
            self.fail(f"{where}: the page does not say that the group EQ is missing")
        is_part = all(any(bench.is_same_band(f, band) for band in expected) for f in found)
        if state != "missing" or not is_part:
            self.fail(f"{where}: EQ {found} instead of {expected} ({state})")


# ---------- Actions ----------


class Actions(World):
    """Every do_...() is one action. `rng` chooses its details."""

    def perform(self, action, seed):
        rng = random.Random(seed)
        self.network.random.seed(seed)
        self._register_steps(None)
        before = self.snapshot()
        try:
            getattr(self, "do_" + action)(rng)
        except UserError as error:
            self.note(f"  refused: {error}")
        except Exception:
            self.fail(f"exception in {action}: " + traceback.format_exc()[-900:])
        self._register_steps(before)
        for bench in self.present:
            if action not in EVENTS:
                bench.forget_overtaken(before["values"].get(bench.id, {}))
                if not bench.is_missing and bench.amp.current and not bench.is_noticed():
                    bench.is_unclear = True  # The action and the new preset get mixed
        self.check_now()

    def _register_steps(self, state):
        """state: what it was like before the new steps, None if the program made them itself."""
        steps = {id(step): step for step in self.controller.history.steps}
        self.snapshots = {
            key: self.snapshots.get(key, (step, state)) for key, step in steps.items()
        }

    def _choose(self, rng):
        bench = rng.choice(self.present)
        return bench, rng.randrange(bench.outputs)

    def _group(self, rng):
        return rng.choice(list(self.controller.groups))

    # ---------- Users: levels and mutes ----------

    def do_gain(self, rng):
        bench, channel = self._choose(rng)
        level = round(rng.uniform(-40, 3), 1)
        self.note(f"level {bench.id}/{channel} = {level}")
        self.controller.set_value(bench.id, f"gain/{channel}", level)

    def do_mute(self, rng):
        bench, channel = self._choose(rng)
        is_muted = rng.randrange(2)
        self.note(f"mute {bench.id}/{channel} = {is_muted}")
        self.controller.set_value(bench.id, f"mute/{channel}", is_muted)
        bench.may_open[channel] = not is_muted
        self.forget_reopening({(bench.id, f"mute/{channel}")})

    def do_mute_group(self, rng):
        name, is_muted = self._group(rng), rng.random() < 0.6
        self.note(f"mute group {name} = {is_muted}")
        for channel in self.controller.groups[name]["kanaele"]:
            amp, index = self.controller.amps.channel(channel)
            if amp and (f"mute/{index}" in amp.current or (is_muted and amp.last_seen)):
                self.bench_of(amp.id).may_open[index] = not is_muted
                self.forget_reopening({(amp.id, f"mute/{index}")})
        self.controller.mute_group(name, is_muted)

    def do_mute_all(self, _):
        self.note("all muted")
        opened = {
            (bench.id, name)
            for bench in self.present
            for name in bench.amp.current
            if name.startswith("mute") and bench.amp.wanted_or_current(name) == 0
        }
        for bench in self.present:
            if bench.amp.last_seen:
                bench.may_open = [False] * bench.outputs
        self.controller.mute_all()
        unread = {
            (bench.id, f"mute/{channel}")
            for bench in self.present
            for channel in range(bench.outputs)
            if not bench.amp.current  # These are muted as soon as they are read
        }
        if opened or unread:
            self.set_reopening(opened | unread)

    def do_open_again(self, _):
        self.note("open again")
        for id_, name in self.may_reopen:
            bench = self.bench_of(id_)
            if bench.amp and bench.amp.wanted.get(name) == 1:
                bench.may_open[int(name.split("/")[1])] = True
        for bench in self.present:
            for channel, time in bench.unseen_mutes.items():
                if self.network.now - time < NOTICE_S:  # Too new, the program cannot know it
                    bench.may_open[channel] = True
            bench.unseen_mutes.clear()
            if bench.is_missing:  # Mutes that wait for it are taken back, also for a new preset
                was_open = zip(bench.may_open, bench.opened())
                bench.may_open = [may_open or is_open for may_open, is_open in was_open]
        self.set_reopening(())
        self.controller.open_again()

    def do_group_gain(self, rng):
        name, gain = self._group(rng), rng.choice((-25, -12, -6, -3, -1, 0, 0, 1, 3))
        before = {bench.id: self._levels(bench) for bench in self.present}
        old_gain = self.controller.groups[name]["gain"]
        self.note(f"level of group {name} = {gain}")
        self.controller.set_group_gain(name, gain)
        for bench in self.present:
            for channel, (old, new) in enumerate(zip(before[bench.id], self._levels(bench))):
                lowest = bench.amp.RANGES["gain"][0]
                if None not in (old, new) and old > lowest:
                    is_expected = new - old <= max(0, gain - old_gain) + 2 * TOLERANCE
                    if not is_expected:
                        self.fail(f"level jumps: {bench.id}/{channel} {old:g} to {new:g}")

    @staticmethod
    def _levels(bench):
        return [bench.amp.wanted_or_current(f"gain/{c}") for c in range(bench.outputs)]

    def do_balance(self, rng):
        name, balance = self._group(rng), rng.choice((-6, -2, 0, 2, 6))
        self.note(f"balance of group {name} = {balance}")
        self.controller.set_group_balance(name, balance)

    # ---------- Users: EQ and groups ----------

    def _change_eq(self, name, request):
        self.note(f"EQ of group {name}: {request}")
        self.controller.change_group_eq(name, request)
        names = self.controller.amps.groups_sharing_eq(name, self.controller.groups)
        self.mark_eq_sent(self.group_places(names))

    def do_eq_band(self, rng):
        request = {"band": rng.randrange(4), "db": rng.choice((-9, -4.5, -3, 0, 2, 6))}
        if rng.random() < 0.5:
            request.update(hz=rng.choice((63, 250, 1000, 8000)), q=rng.choice((0.7, 1.4, 5)))
        self._change_eq(self._group(rng), request)

    def do_eq_page(self, rng):
        requests = [{"seite": "A"}, {"seite": "B"}, {"ein": False}, {"ein": True}]
        self._change_eq(self._group(rng), rng.choice([*requests, {"kopie": 1}, {"flach": 1}]))

    def do_input_eq(self, rng):
        name = self._group(rng)
        self.note(f"switch on the input EQ of group {name}")
        self.controller.enable_input_eq(name)

    def do_send_eq(self, _):
        self.note("send the group EQ again")
        self.controller.send_eq_again()
        used = [name for name, group in self.controller.groups.items() if group["eq_benutzt"]]
        self.mark_eq_sent(self.group_places(used))
        for bench in self.present:  # This cannot be undone
            names = [name for name in bench.amp.current if name.startswith("eq")]
            bench.changed_at.update(dict.fromkeys(names, self.network.now))

    def do_regroup(self, rng):
        channels = [
            f"{bench.id}/{channel}" for bench in self.present for channel in range(bench.outputs)
        ]
        names = rng.choice((["Alle"], ["Tops", "Subs"], ["Alle", "Tops", "Subs"]))
        selection = {name: [] for name in names}
        for channel in channels:
            name = rng.choice([*names, None]) if rng.random() < 0.5 else names[0]
            if name:
                selection[name].append(channel)
        self.note(f"groups {selection}")
        places = self.group_places()
        self.controller.set_groups(selection)
        self.mark_eq_sent(places + self.group_places())

    def do_rename(self, rng):
        name, new_name = self._group(rng), rng.choice(("Alle", "Tops", "Subs", "Delay"))
        self.note(f"rename group {name} to {new_name}")
        before = self.snapshot()["values"]
        self.controller.rename_group(name, new_name)
        if self.snapshot()["values"] != before:
            self.fail("another name changes values")

    # ---------- Users: undo and saved states ----------

    def do_undo(self, _):
        steps = self.controller.history.steps
        step = steps[-1] if steps else None
        self.note(f"undo {step.text if step else ''}")
        if not step:
            self.controller.undo(0, [])
            return
        _, state = self.snapshots.get(id(step), (None, None))
        members = self._list_members()
        for (id_, name), value in step.values.items():
            if name.startswith("mute"):
                self.bench_of(id_).may_open[int(name.split("/")[1])] = value == 0
        shown = self.controller.describe()["rueckgaengig"]
        self.controller.undo(shown["nr"], shown["fragen"])
        if state:
            self._check_undone(state)
        self._expect_eq_or_notice()
        kept = self._list_members()
        if (
            members != kept
            and not step.text.startswith(("Kanäle", "Stand"))
            and "umbenannt" not in step.text
        ):
            self.fail(f"undo of {step.text} changed the groups: {members} to {kept}")

    def _expect_eq_or_notice(self):
        """An amplifier without the group EQ gets nothing by itself, but the page has to say so."""
        for bench, place in self.group_places():
            if bench.eq[place] != "foreign":
                bench.eq[place] = "older"

    def _check_undone(self, state):
        is_same = True
        reopening = state["reopening"]
        for bench in self.present:
            changes = [
                name
                for name, change_time in bench.changed_at.items()
                if change_time >= state["time"]
            ]
            touched = {
                (bench.id, name)
                for name, change_time in bench.muted_at.items()
                if change_time >= state["time"]
            }
            reopening -= touched
            if bench.epoch != state["epochs"][bench.id]:
                is_same = False
                if bench.preset_count != state["presets"][bench.id]:
                    reopening = {key for key in reopening if key[0] != bench.id}
                continue
            is_same = is_same and not changes
            if not any(name.startswith("eq") for name in changes):
                bench.eq = dict(state["eq"][bench.id])
            self._check_restored_values(bench, state["values"][bench.id], changes)
        self.set_reopening(reopening)
        if is_same and _without_base_levels(state["groups"]) != _without_base_levels(
            self.controller.groups
        ):
            self.fail("undo does not bring back the groups")

    def _check_restored_values(self, bench, values, changes):
        for name, value in values.items():
            current = bench.amp.wanted_or_current(name)
            tolerance = 0.6 if name.startswith("eqhz") else TOLERANCE
            if self.type == "IPD" and name.startswith("mute"):
                continue  # It brings back its mutes a while after power-on
            level = "eqdb/" + name.split("/", 1)[1]
            if name.startswith("eq") and name != level and not values.get(level):
                continue  # Nobody hears the frequency of a flat band
            is_known = None not in (value, current) and name not in changes
            if is_known and abs(current - value) > tolerance:
                self.fail(f"undo: {bench.id} {name} is {current:g} instead of {value:g}")

    def do_save_state(self, _):
        name = f"Stand {len(self.states) + 1}"
        self.note(f"save state {name}")
        self.controller.save_state(name)
        self.states[name] = {
            bench.id: (
                [bench.amp.value_when_on(f"mute/{c}") == 0 for c in range(bench.outputs)],
                dict(bench.eq),
            )
            for bench in self.present
        }

    def do_load_state(self, rng):
        if not self.states:
            return
        name = rng.choice(list(self.states))
        lines = self.controller.compare_state(name)
        left_out = [line for line in lines if "nicht verbunden" in line or "ausgelassen" in line]
        self.note(f"load state {name} {left_out}")
        skipped = [
            bench
            for bench in self.present
            if any(bench.amp.display_name() in line for line in left_out)
        ]
        for id_, (opened, eq) in self.states[name].items():
            bench = self.bench_of(id_)
            if bench in self.present and bench not in skipped and bench.amp.current:
                bench.may_open = list(opened)
                is_changed = bench.has_unread_values("eq")
                bench.eq = dict.fromkeys(eq, "foreign") if is_changed else dict(eq)
        self.controller.load_state(name, lines)
        self._expect_eq_or_notice()

    def do_lock(self, rng):
        self.controller.set_keeps_own_values(rng.random() < 0.5)
        self.note(f"program keeps its own values: {self.controller.keeps_own_values}")

    # ---------- Events: packets and presence ----------

    def do_network(self, rng):
        self.network.loss = rng.choice((0, 0, 0.05, 0.2, 0.4))
        self.network.lateness = rng.choice((0, 0, 0.1, 0.3)) if self.type == "CVR" else 0
        self.note(f"loss {self.network.loss:.0%}, late answers {self.network.lateness:.0%}")

    def do_vanish(self, rng):
        bench, _ = self._choose(rng)
        bench.is_missing = not bench.is_missing
        self.note(f"{bench.id} is {'missing' if bench.is_missing else 'back'}")

    def do_appear(self, _):
        if self.later:
            bench = self.later.pop()
            self.note(f"{bench.id} is found")
            self.connect(bench)
            if self.controller.describe()["alles_stumm"]:  # Then it is muted, too
                outputs = {(bench.id, f"mute/{channel}") for channel in range(bench.outputs)}
                self.set_reopening(self.may_reopen | outputs)
            bench.eq = dict.fromkeys(bench.eq, "missing")

    def do_crash(self, _):
        self.note("the program crashes and starts again")
        self.network.is_crashed = True
        raise Crash

    # ---------- Events: somebody at the amplifier ----------

    def _is_ours(self, bench, name):
        """The program will write its own value again, or is about to send a new one."""
        amp = bench.amp
        is_sending = name in amp.wanted and amp.confirmed.get(name) != amp.wanted[name]
        # In the first seconds the IPD can report an older state, which is overwritten
        seconds = amp.seconds_since_power_on()
        is_starting = self.type == "IPD" and seconds is not None and seconds < 15
        return is_sending or (
            name in amp.wanted and (self.controller.keeps_own_values or is_starting)
        )

    def _change_by_hand(self, bench, name, value):
        """Expect that the program adopts a value."""
        kind, channel = name.split("/")
        bench.changed_at[name] = self.network.now
        if kind != "mute":
            return
        if not self.controller.keeps_own_values:
            if (bench.id, name) in self.may_reopen:
                bench.unseen_mutes[int(channel)] = self.network.now
            self.forget_reopening({(bench.id, name)})
        # After an interruption the program insists on its mutes
        bench.muted_at[name] = self.network.now
        if not self._is_ours(bench, name):
            bench.may_open[int(channel)] = not value
        elif not value:
            bench.opened_while_muting.add(int(channel))

    def do_hand_value(self, rng):
        bench, channel = self._choose(rng)
        if bench.simulator.is_standby or bench.amp.is_preparing_standby:
            return
        kind = rng.choice(("gain", "mute", "einaus") if self.type == "CVR" else ("gain", "mute"))
        value = round(rng.uniform(-30, 0), 1) if kind == "gain" else rng.randrange(2)
        name = f"{kind}/{channel}"
        if bench.read_values()[name] != value:
            self.note(f"by hand: {bench.id} {name} = {value}")
            self._change_by_hand(bench, name, value)
            bench.write_by_hand(name, value)

    def do_hand_band(self, rng):
        bench, _ = self._choose(rng)
        used = [place for place, band in bench.read_bands().items() if band["db"]]
        if (
            not used
            or self.controller.keeps_own_values
            or bench.simulator.is_standby
            or bench.amp.is_preparing_standby
        ):
            return
        place = rng.choice(used)
        name = bench.own_band_name(*place)
        is_own = place in bench.eq_places
        db = rng.choice((-7.5, -1.5, 4.5))
        self.note(f"by hand: {bench.id} input {place[0]} band {place[1]} = {db} dB ({name})")
        bench.write_band(place, db)
        bench.changed_at.update(
            {
                f"eq{k}/{place[0]}/{i}": self.network.now
                for k in ("db", "typ", "ein")
                for i in range(4)
            }
        )
        bench.band_changed_at = self.network.now
        if is_own:
            bench.eq[place[0]] = "foreign"
        else:
            bench.bands[place] = bench.read_bands()[place]

    def do_hand_preset(self, rng):
        bench, slot = self._choose(rng)
        if bench.simulator.is_standby or bench.amp.is_preparing_standby:
            return
        self.note(f"by hand: {bench.id} loads preset {slot}")
        is_sending = bool(bench.amp.pending_names())
        keeps_muted = self._pending_mutes(bench)
        is_same = bench.is_loaded(slot)
        bench.load_by_hand(slot)
        bench.remember_boot()
        if is_same:
            self._same_preset_again(bench)
            return
        self.another_preset(bench)
        opened = bench.opened()
        bench.may_open = [is_open and c not in keeps_muted for c, is_open in enumerate(opened)]
        bench.is_unclear = bench.is_unclear or is_sending

    @staticmethod
    def _pending_mutes(bench):
        """A mute that has not arrived yet is meant for whatever is playing now."""
        amp = bench.amp
        return {
            channel
            for channel in range(bench.outputs)
            if amp.wanted.get(f"mute/{channel}") == 1 and amp.confirmed.get(f"mute/{channel}") != 1
        }

    def do_restart_amp(self, rng):
        bench, _ = self._choose(rng)
        if bench.amp.is_preparing_standby:
            return
        self.note(f"{bench.id} starts again with the values of its preset")
        bench.restart()
        self._same_preset_again(bench)

    def _same_preset_again(self, bench):
        """The program cannot tell this from many changes by hand."""
        for name in [*bench.read_values(), *bench.expected()]:
            bench.changed_at[name] = self.network.now
        bench.eq = dict.fromkeys(range(bench.outputs), "foreign")
        for place, band in bench.read_bands().items():
            if bench.own_band_name(*place) not in bench.amp.wanted:
                bench.bands[place] = band
        keeps_muted = self._pending_mutes(bench)
        for channel, is_open in enumerate(bench.opened()):
            if is_open and channel not in keeps_muted:
                bench.may_open[channel] = True

    # ---------- Standby of the IPD ----------

    def do_standby(self, _):
        amp = self.benches[0].amp
        if self.type == "IPD":
            self.note("standby")
            amp.command = STANDBY_COMMAND

    def do_power_on(self, _):
        if self.type == "IPD":
            self.note("power on")
            self.benches[0].amp.command = POWER_ON_COMMAND


def _without_base_levels(groups):
    return {name: {**group, "basis": None} for name, group in groups.items()}


class Jobs(Actions):
    """Actions that wait: jobs of the setup, the end of the program, and resting."""

    def _run(self, bench, action, **parameters):
        """Returns (result or None, whether the amplifier has changed)."""
        before = copy.copy(bench.simulator.settings)
        result = None
        bench.job = action if action not in ("send", "power") else None
        bench.is_sending_preset = action == "send"
        address = (bench.type, bench.ip)
        try:
            result = self._run_and_agree(address, action, parameters)
        except UserError as error:
            self.note(f"  refused: {error}")
        finally:
            bench.job = None
            bench.is_sending_preset = False
        return result, before != bench.simulator.settings

    def _run_and_agree(self, address, action, parameters):
        try:
            return amp_actions.run(self, address, action, lambda *_: None, **parameters)
        except NothingChangedError as question:
            self.note("  asks first, and the user agrees")
            agreed = str(question).split("|")[1].split("\n")
        parameters = {**parameters, "agreed_risks": agreed}
        return amp_actions.run(self, address, action, lambda *_: None, **parameters)

    def _start_job(self, rng, text):
        """Somebody else goes on working meanwhile."""
        self.note(text)
        for _ in range(rng.randrange(3)):
            action, seed = rng.choice(DURING_JOBS), rng.random()
            delay = self.network.now - START + rng.choice((0.03, 0.3, 1, 3, 8)) * rng.random()
            self.network.at(delay, lambda a=action, s=seed: self.perform(a, s))

    def _can_start(self, bench):
        return bench.amp.is_ready and not bench.amp.is_preparing_standby

    @staticmethod
    def _mute_after_job(bench, result, has_changed):
        """A job that could not even begin leaves the outputs as they were."""
        if result is not None or has_changed:
            bench.may_open = [False] * bench.outputs

    def _finish_preset_job(self, bench, result, has_changed, bands=None):
        if result is not None:
            self.another_preset(bench)
            bench.remember_boot()
            if bands:
                bench.bands = bands
        elif has_changed:
            self.another_preset(bench)
            bench.is_unclear = True
        else:
            bench.eq = dict.fromkeys(bench.eq, "older")
        bench.epoch += 1

    def do_job_load(self, rng):
        bench, slot = self._choose(rng)
        if self._can_start(bench):
            self._start_job(rng, f"job: {bench.id} loads slot {slot}")
            number = 5 + slot % 3 if self.type == "CVR" else 7 + slot % 2
            outcome = self._run(bench, "load", slot=number, mute="stumm")
            self._mute_after_job(bench, *outcome)
            self._finish_preset_job(bench, *outcome)

    def do_job_read(self, rng):
        bench, _ = self._choose(rng)
        if not self._can_start(bench):
            return
        self._start_job(rng, f"job: read {bench.id}")
        bands = dict(bench.bands)
        result, _ = self._run(bench, "read")
        if result and not bench.is_unclear:
            self.stored_preset = (bench, result, bands, self._group_eqs())

    def _group_eqs(self):
        return {
            name: [group[key] for key in ("A", "B", "seite", "ein")]
            for name, group in copy.deepcopy(self.controller.groups).items()
        }

    def do_job_send(self, rng):
        if not self.stored_preset:
            return
        bench, preset, bands, group_eqs = self.stored_preset
        if bench not in self.present or not self._can_start(bench):
            return
        mute = rng.choice(("vorher", "stumm", "preset"))
        self._start_job(rng, f"job: send the stored preset to {bench.id}, mutes: {mute}")
        if mute == "preset":
            bench.may_open = [channel["offen"] for channel in preset["kanaele"]]
        outcome = self._run(bench, "send", preset=copy.deepcopy(preset), mute=mute)
        if mute == "stumm":
            self._mute_after_job(bench, *outcome)
        self._finish_preset_job(bench, *outcome, bands)
        # It can contain a group EQ that is another one now. Nobody can tell it from its own filters
        bench.is_unclear = bench.is_unclear or group_eqs != self._group_eqs()

    def do_job_back_up(self, rng):
        bench, _ = self._choose(rng)
        if self._can_start(bench):
            self._start_job(rng, f"job: back up {bench.id}")
            folder = AutomaticBackups.folder
            result, has_changed = self._run(bench, "back_up", folder=folder)
            self._mute_after_job(bench, result, has_changed)
            bench.epoch += 1
            has_failed = not result or bool(result["fehler"])
            bench.is_unclear = bench.is_unclear or (has_failed and has_changed)

    def do_job_power(self, rng):
        bench, _ = self._choose(rng)
        if self._can_start(bench):
            turn_on = bool(bench.simulator.is_standby)
            self._start_job(rng, f"job: {bench.id} {'on' if turn_on else 'standby'}")
            self._run(bench, "power", turn_on=turn_on)
            bench.epoch += 1

    # ---------- Resting and the end of the program ----------

    def do_rest(self, _):
        self.note("rest")
        self.rest()

    def do_quit(self, _):
        self.note("quit, the amplifiers keep their state")
        self.controller.write_files(now=True)
        self.restart_program()

    def _bring_back(self):
        """Everybody is there and switched on, so that the end can be compared."""
        self.network.loss = self.network.lateness = 0
        for bench in self.present:
            bench.is_missing = False
        self.rest()

    def do_quit_and_reset(self, _):
        self._bring_back()
        self.note("quit and take everything back")
        for bench in self.present:
            bench.amp.reset()
        self.observe(20)
        self.controller.write_files(now=True)
        self._check_packets()
        for bench in self.present:
            if not bench.simulator.is_standby:
                self._check_original(bench)
        self.restart_program()
        for bench in self.present:
            # In standby nothing could be taken back. The page tells that
            bench.eq = dict.fromkeys(bench.eq, "older" if bench.simulator.is_standby else "ok")

    def _check_original(self, bench):
        current = bench.read_values()
        for name, value in bench.values.items():
            if name.startswith("mute") and current[name]:
                continue  # Muted is always safe, for example if it was muted before the reading
            if name.startswith("mute") and name in bench.changed_at:
                continue
            if (
                name.startswith("gain")
                and name in bench.changed_at
                and (value is None or current[name] <= value)
            ):
                continue  # A change by hand may stay if it is quieter
            if value is not None and abs(current[name] - value) > TOLERANCE:
                self.fail(f"after reset: {bench.id} {name} is {current[name]:g}, not {value:g}")
        if bench.foreign_bands():
            self.fail(f"after reset: {bench.id} still has the filters {bench.foreign_bands()}")

    def do_undo_everything(self, rng):
        self._bring_back()
        while self.controller.history.steps and not self.faults:
            self.do_undo(rng)
        self.rest()


# ---------- Sequences ----------

WEIGHTS = {
    **dict.fromkeys(("gain", "mute", "mute_group", "mute_all", "open_again", "group_gain"), 6),
    **dict.fromkeys(("eq_band", "undo", "hand_value"), 8),
    **dict.fromkeys(("balance", "eq_page", "regroup", "save_state", "load_state", "network"), 3),
    **dict.fromkeys(("send_eq", "hand_band", "hand_preset", "vanish", "crash", "restart_amp"), 3),
    **dict.fromkeys(("input_eq", "lock", "rename", "appear", "quit", "quit_and_reset"), 1),
    **dict.fromkeys(("job_load", "job_read", "job_send", "job_power", "rest"), 2),
    "job_back_up": 0.5,
    "standby": 2,
    "power_on": 3,
}
WAITING = {"rest", "quit", "quit_and_reset", "undo_everything"}
"""They let time pass themselves, as all jobs do."""
EVENTS = {
    *("network", "vanish", "appear", "crash", "hand_value", "hand_band", "hand_preset"),
    *("restart_amp", "rest", "undo_everything", "quit_and_reset"),
}
"""The others are done by a user of the program."""
CHANGES_EQ = ("eq_band", "eq_page", "regroup", "undo", "load_state")
DURING_JOBS = ("mute_all", "mute_group", "gain", "group_gain", "eq_band", "undo", "open_again")
PAUSES = (0.01, 0.05, 0.2, 1, 3, 8)
LAST_ACTIONS = ("rest", "undo_everything", "quit_and_reset")


def create_sequence(seed):
    """[(action, pause after it, seed)]"""
    rng = random.Random(seed)
    names, weights = list(WEIGHTS), list(WEIGHTS.values())
    actions = rng.choices(names, weights, k=rng.randrange(4, 40))
    sequence = [(name, rng.choice(PAUSES) * (0.5 + rng.random()), rng.random()) for name in actions]
    if rng.random() < 0.9:
        sequence.insert(0, ("rest", 0, 0))
    return [*sequence, ("rest", 0, 0), (rng.choice(LAST_ACTIONS), 0, 0), ("rest", 0, 0)]


def run_sequence(amp_type, seed, sequence, log=None):
    """Returns the faults. Stops at the first one."""
    environment.connect_cvr = lambda: CvrConnection(45454, 45455)
    world = Jobs(amp_type, seed, log)
    with world.network.installed():
        start = world.network.now
        for action, pause, action_seed in sequence:
            if world.faults:
                break
            if action in WAITING or action.startswith("job_"):
                world.perform(action, action_seed)
                world.observe(pause)
                continue
            # In the middle of the traffic, as it happens with several threads
            delay = world.network.now - START + 0.05 * random.Random(action_seed).random()
            world.network.at(delay, lambda a=action, s=action_seed: world.perform(a, s))
            world.observe(0.05 + pause)
        seconds = max(1, world.network.now - start)
    if world.network.packets / seconds > MAX_PACKETS_PER_SECOND:
        world.fail(f"{world.network.packets / seconds:.0f} packets per second")
    return world.faults


def kind_of(fault):
    return "".join(c for c in fault if c.isalpha())[:25]


def shorten(amp_type, seed, sequence, kind):
    """Leave out as many actions as possible while the same kind of fault still appears."""

    def still_fails(shorter):
        faults = run_sequence(amp_type, seed, shorter)
        return bool(faults) and kind_of(faults[0]) == kind

    size = len(sequence) // 2
    while size:
        position = 0
        while position < len(sequence):
            shorter = sequence[:position] + sequence[position + size :]
            if still_fails(shorter):
                sequence = shorter
            else:
                position += size
        size //= 2
    return sequence


def report(amp_type, seed, sequence, faults):
    shortest = shorten(amp_type, seed, sequence, kind_of(faults[0]))
    log = []
    run_sequence(amp_type, seed, shortest, log)
    print(f"Shortest sequence, {len(shortest)} of {len(sequence)} actions:", *log, sep="\n  ")


def parse_arguments():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=60, help="sequences for each type")
    parser.add_argument("--amp", choices=("CVR", "IPD"), help="default: both")
    parser.add_argument("--log", action="store_true", help="print every sequence")
    return parser.parse_args()


def main():
    arguments = parse_arguments()
    with tempfile.TemporaryDirectory() as folder:
        AutomaticBackups.folder = folder
        for amp_type in [arguments.amp] if arguments.amp else ["CVR", "IPD"]:
            for seed in range(arguments.seed, arguments.seed + arguments.count):
                sequence = create_sequence(seed)
                log = [] if arguments.log else None
                faults = run_sequence(amp_type, seed, sequence, log)
                print(*(log or ()), sep="\n", end="")
                check(f"{amp_type} sequence {seed}", not faults, faults[:3])
                if faults:
                    report(amp_type, seed, sequence, faults)
    finish()


if __name__ == "__main__":
    main()
