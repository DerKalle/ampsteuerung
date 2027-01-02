# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The IPD when something goes wrong: outputs must be muted as soon as possible, or the user must
be told that they can be open.

Torn connections, late answers, locked presets, and an amplifier that ignores mutes after power-on.
"""

import contextlib
import os
import struct
import tempfile
import time

from checks import check, finish
from sample_presets import ipd_settings
from simulators import IpdSimulator
from t_protocol import (
    IPD_GAIN,
    IPD_ID,
    IPD_IP,
    IPD_MUTES,
    OneAmp,
    edited,
    run_action,
    run_ipd,
    scene,
)

from ampcontrol.errors import UserError
from ampcontrol.formats.ipd import encode_preset, without_link
from ampcontrol.protocol.backups import AutomaticBackups, back_up_amp
from ampcontrol.protocol.environment import environment
from ampcontrol.protocol.ipd.device import IpdDevice
from ampcontrol.protocol.ipd.observer import ObservedIpd
from ampcontrol.server import amp_actions
from ampcontrol.server.jobs import JobRunner

LOAD, SAVE, STANDBY, POWER_ON = ((11, 26, 0, number) for number in (1, 2, 4, 5))
PRESSED, RELEASED = b"\1", b"\0"
PRESET_NAME = (9, 16, 0, 0)
STATUS = (13, 35, 0, 0)
LOCKED = 1
SLOT, OTHER_SLOT = 6, 9
SLOT_NAME = "CA1215_Top80"
MAYBE_OPEN = "können offen sein"


def settings_with(mute):
    return {**ipd_settings(), **dict.fromkeys(IPD_MUTES, mute)}


def create_simulator(*, is_open=True, **options):
    """Both of its slots are stored with open outputs."""
    simulator = IpdSimulator(settings_with(b"\0"), 0, **options)
    simulator.store_slot(OTHER_SLOT, "Nine", settings_with(b"\0"))
    if not is_open:
        simulator.settings.update(settings_with(b"\1"))
    return simulator


@contextlib.contextmanager
def device_scene(title, simulator):
    with scene(title, ipds={IPD_IP: simulator}):
        device = IpdDevice(IPD_IP)
        yield device
        device.close()


@contextlib.contextmanager
def observed_scene(title, simulator):
    """Yields (network, observed amplifier, what the actions of the setup need)."""
    with scene(title, ipds={IPD_IP: simulator}) as network:
        amp = ObservedIpd(IPD_IP)
        rig = OneAmp(amp)
        run_ipd(network, amp, 6)
        yield network, amp, rig


def read_preset():
    device = IpdDevice(IPD_IP)
    preset = device.read_preset()
    device.close()
    return preset


def fault_of(action):
    try:
        action()
    except UserError as error:
        return str(error)
    return ""


def at(network, seconds, action):
    network.at(network.now - 1_000_000 + seconds, action)


def seconds_until_muted(simulator, run):
    """Returns how long the outputs were open during run()."""
    simulator.note_packet()
    before = simulator.open_seconds
    run()
    simulator.note_packet()
    return simulator.open_seconds - before


# ---------- Torn connections ----------


def test_cut_while_loading():
    for value in (PRESSED, RELEASED):
        for is_taken in (False, True):
            simulator = create_simulator(is_open=False)
            title = f"connection tears at {value} of the load button, taken: {is_taken}"
            with device_scene(title, simulator) as device:
                simulator.cuts = [(LOAD, value, is_taken)]
                fault = fault_of(lambda d=device: d.load_slot(OTHER_SLOT, mute="stumm"))
                is_muted = not any(simulator.open_outputs())
                check("reported and muted", fault and is_muted, (fault, simulator.open_outputs()))
                check("no false alarm", MAYBE_OPEN not in fault and not device.may_be_open, fault)


def test_cut_while_saving():
    for button, value in ((LOAD, RELEASED), (SAVE, PRESSED), (SAVE, RELEASED)):
        simulator = create_simulator(is_open=False)
        with device_scene(f"connection tears while saving, {button} {value}", simulator) as device:
            preset = edited(device.read_preset())
            simulator.cuts = [(button, value, True)]
            fault = fault_of(
                lambda d=device, p=preset: d.save_slot(p, OTHER_SLOT, "X", replaced_name="Nine")
            )
            check("reported and muted", fault and not any(simulator.open_outputs()), fault)


def test_amp_disappears_while_loading():
    simulator = create_simulator()
    with observed_scene("amplifier disappears while loading", simulator) as (network, amp, rig):

        def disappear():
            simulator.is_offline = True
            simulator.cuts = [(LOAD, RELEASED, True)]

        at(network, 2, disappear)
        fault = run_action(rig, amp, "load", slot=OTHER_SLOT, mute="stumm")
        check("the user is warned", MAYBE_OPEN in fault and any(simulator.open_outputs()), fault)
        simulator.is_offline = False
        run_ipd(network, amp, 10)
        check("muted when it is back", not any(simulator.open_outputs()), amp.describe())


# ---------- Open only for a moment ----------


def test_open_while_loading():
    for late in (0, 1, 3):
        simulator = create_simulator(late=late)
        with device_scene(f"load and save, answers {late} packets late", simulator) as device:
            check_open_seconds(simulator, device)


def check_open_seconds(simulator, device):
    loaded = []

    def load():
        loaded.append(device.load_slot(OTHER_SLOT, mute="stumm"))

    open_seconds = seconds_until_muted(simulator, load)
    # 4 s of them are for the button, as determined at the amplifier
    check("open for less than 5 s while loading", open_seconds < 5, open_seconds)
    opened = [channel["offen"] for channel in loaded[0]["kanaele"]]
    check("the preset has the mutes of the slot", opened == [True, True], opened)
    check("muted", not any(simulator.open_outputs()))
    preset = edited(loaded[0])

    def save():
        device.save_slot(preset, OTHER_SLOT, "New", replaced_name="Nine")

    open_seconds = seconds_until_muted(simulator, save)
    check("open for less than 14 s while saving", open_seconds < 14, open_seconds)
    name, stored = simulator.slot_content(OTHER_SLOT)
    wanted = encode_preset(without_link(preset))
    is_right = all(stored[address] == value for address, value in wanted.items())
    check("saved", name == "New" and is_right, name)


def test_mute_all_while_reading():
    for late in (0, 1):
        simulator = create_simulator(late=late)
        title = f"all muted while reading, answers {late} packets late"
        with observed_scene(title, simulator) as (network, amp, rig):
            at(network, 0.3, rig.controller.mute_all)
            result = []

            def read(amp=amp, rig=rig, result=result):
                start = time.monotonic()
                result.append(run_action(rig, amp, "read"))
                result.append(time.monotonic() - start)

            open_seconds = seconds_until_muted(simulator, read)
            check("the reading goes on", result[0] == "" and result[1] > 2, result)
            check("muted within a second", open_seconds < 1.3, open_seconds)
            run_ipd(network, amp, 5)
            check("stays muted", not any(simulator.open_outputs()))


def test_mute_all_right_after_a_job():
    simulator = create_simulator(late=3)
    with observed_scene("all muted right after a job", simulator) as (network, amp, rig):
        run_action(rig, amp, "device", name=None)
        rig.controller.mute_all()
        seconds = seconds_until_muted(simulator, lambda: run_ipd(network, amp, 10))
        check("before everything is read", seconds < 0.1, seconds)
        run_action(rig, amp, "device", name=None)
        for address in IPD_MUTES:
            simulator.settings[address] = b"\0"
        amp.wanted.clear()
        at(network, 0.2, rig.controller.mute_all)
        seconds = seconds_until_muted(simulator, lambda: run_ipd(network, amp, 10))
        check("also in the middle of the reading", seconds < 0.4, seconds)


def test_muted_while_opening():
    """Somebody mutes while the last step of a job opens the outputs."""
    simulator = create_simulator()
    with device_scene("all muted while a job opens the outputs", simulator) as device:
        preset = edited(device.read_preset())  # An empty one would need a confirmation
        muted = set()
        device.muted_channels = lambda: muted
        write = simulator.write

        def write_and_mute(address, value):
            write(address, value)
            if address == IPD_MUTES[1] and value == b"\0":
                muted.update((0, 1))

        simulator.write = write_and_mute
        result = device.send_preset(preset, mute="preset")
        is_muted = result["offen"] == [False, False] and not any(simulator.open_outputs())
        check("muting wins", is_muted, (result["offen"], simulator.open_outputs()))


# ---------- Power-on ----------


def test_switching_on():
    """ "All muted", then standby at the amplifier: it starts open and ignores mutes for 7 s."""
    cuts = ([], [(POWER_ON, PRESSED, True)], [(POWER_ON, RELEASED, True)])
    for cut in cuts:
        simulator = create_simulator(starts_slowly=True)
        title = f"switch on after standby at the amplifier, {len(cut)} cuts {cut}"
        with observed_scene(title, simulator) as (network, amp, rig):
            rig.controller.mute_all()
            run_ipd(network, amp, 5)
            simulator.switch_power(turn_on=False)
            run_ipd(network, amp, 5)
            simulator.cuts = list(cut)
            fault = run_action(rig, amp, "power", turn_on=True)
            check("a fault is reported", bool(fault) == bool(cut), fault)
            check("muted at the end of the job", not any(simulator.open_outputs()), fault)
            run_ipd(network, amp, 60)
            check("stays muted", not any(simulator.open_outputs()), amp.wanted)


def test_switching_on_fails():
    """The outputs stay muted, but the next try opens them as before standby."""
    simulator = create_simulator(starts_slowly=True)
    with observed_scene("switching on fails at first", simulator) as (network, amp, rig):
        run_action(rig, amp, "power", turn_on=False)
        run_ipd(network, amp, 5)
        simulator.cuts = [(POWER_ON, PRESSED, False)]
        check("reported", run_action(rig, amp, "power", turn_on=True))
        run_ipd(network, amp, 5)
        check("still in standby", simulator.is_standby and amp.is_standby)
        check("second try", run_action(rig, amp, "power", turn_on=True) == "")
        run_ipd(network, amp, 60)
        check("open as before standby", all(simulator.open_outputs()), amp.wanted)


# ---------- Locked presets ----------


def act(rig, action, **parameters):
    return amp_actions.run(rig, ("IPD", IPD_IP), action, lambda *_: None, **parameters)


def test_locked_slot():
    simulator = create_simulator(is_open=False, slot_rights={OTHER_SLOT: LOCKED})
    with observed_scene("locked slot, stored open", simulator) as (_, amp, rig):
        preset = read_preset()
        result = act(rig, "load", slot=OTHER_SLOT, mute="stumm")
        check("loading reports the open outputs", result["offen"] == [1, 2], result["offen"])
        log = rig.controller.journal.recent()
        check("also in the log", "noch offen: 1, 2" in str(log[-1]), log[-1:])
        result = act(rig, "load", slot=SLOT, mute="stumm")
        is_muted = result["offen"] == [] and not any(simulator.open_outputs())
        check("another preset can be loaded and is muted", is_muted, result["offen"])
        request = {"slot": OTHER_SLOT, "name": "New", "replaced_name": "Nine"}
        fault = run_action(rig, amp, "save", preset=preset, **request)
        is_told = "gesperrt" in fault and "nichts gespeichert" in fault and "ist offen" in fault
        check("saving tells what is loaded and open", is_told, fault)
        check("nothing saved", simulator.slot_content(OTHER_SLOT)[0] == "Nine")
        result = act(rig, "back_up", folder=tempfile.mkdtemp())
        check("backup of a locked preset: outputs reported", result["offen"] == [1, 2], result)


# ---------- Values that are not taken ----------


def test_name_is_not_taken():
    simulator = create_simulator(ignored=[PRESET_NAME])
    with device_scene("the name is not taken", simulator) as device:
        preset = edited(device.read_preset())
        before = simulator.slot_content(SLOT)
        fault = fault_of(lambda: device.save_slot(preset, SLOT, "New", replaced_name=SLOT_NAME))
        check("nothing saved", "nichts gespeichert" in fault, fault)
        check("the slot is as before", simulator.slot_content(SLOT) == before)
        check("muted", not any(simulator.open_outputs()))


def test_value_arrives_in_the_last_round():
    simulator = create_simulator()
    with device_scene("a mute is taken at the sixth time", simulator) as device:
        write = simulator.write
        refusals = [IPD_MUTES[0]] * 5

        def write_late(address, value):
            if address in refusals:
                refusals.remove(address)
            else:
                write(address, value)

        simulator.write = write_late
        fault = fault_of(lambda: device.load_slot(OTHER_SLOT, mute="stumm"))
        check("no fault", not fault and not refusals, fault)


def test_eq_band_with_old_level():
    level, switch = (5, 0, 0, 9), (5, 24, 0, 9)
    simulator = create_simulator(ignored=[level])
    simulator.settings.update({level: struct.pack(">h", 1200), switch: b"\0"})
    with observed_scene("the level of an EQ band is not taken", simulator) as (network, amp, rig):
        rig.controller.change_group_eq("Alle", {"band": 0, "hz": 100, "db": -3, "q": 1.4})
        run_ipd(network, amp, 15)
        check("the band stays off", simulator.settings[switch] == b"\0")
        check("the other channel has it", simulator.settings[(5, 24, 1, 9)] == b"\1")
        check("the user sees that it is missing", "eqdb/0/0" in amp.describe()["warten"])


def test_value_with_wrong_size():
    simulator = create_simulator()
    read = simulator.read
    answers = {"count": 0}

    def read_damaged(address):
        if address == IPD_GAIN:
            answers["count"] += 1
            if answers["count"] % 2:
                return b"\1"
        return read(address)

    simulator.read = read_damaged
    with observed_scene("a value has a wrong size", simulator) as (network, amp, rig):
        connections = [entry for entry in network.log if entry[1] == "connect"]
        check("the connection stays", len(connections) == 1 and not amp.fault, amp.fault)
        rig.controller.set_value(IPD_ID, "gain/0", -10)
        rig.controller.mute_all()
        run_ipd(network, amp, 5)
        check("muted", not any(simulator.open_outputs()))
        check("level arrived", simulator.settings[IPD_GAIN] == struct.pack(">h", -1000))
        check("the setup reads it, too", read_preset()["kanaele"][0]["gain"] == -10)


# ---------- End of the program ----------


def test_end_during_a_job():
    jobs = JobRunner()
    finished = []

    def work(_report):
        time.sleep(0.5)
        finished.append(True)

    jobs.start(work)
    jobs.finish()
    check("a running job is finished before the program ends", finished and not jobs.is_busy)
    simulator = create_simulator()
    with device_scene("the program ends during a backup", simulator) as device:
        folder = tempfile.mkdtemp()
        result = back_up_amp(device, folder=folder)
        check("it loads no more slots", result["anzahl"] == 0 and result["fehler"], result)
        is_muted = result["offen"] == [] and not any(simulator.open_outputs())
        check("muted, with the preset from before", is_muted and os.listdir(folder))
    environment.is_ending = False


def main():
    with tempfile.TemporaryDirectory() as folder:
        AutomaticBackups.folder = folder
        for test in (
            test_cut_while_loading,
            test_cut_while_saving,
            test_amp_disappears_while_loading,
            test_open_while_loading,
            test_mute_all_while_reading,
            test_mute_all_right_after_a_job,
            test_muted_while_opening,
            test_switching_on,
            test_switching_on_fails,
            test_locked_slot,
            test_name_is_not_taken,
            test_value_arrives_in_the_last_round,
            test_eq_band_with_old_level,
            test_value_with_wrong_size,
            test_end_during_a_job,
        ):
            test()
    finish()


if __name__ == "__main__":
    main()
