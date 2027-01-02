# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Nothing gets louder by itself: taking back, regrouping, lost connections, refused mutes.

Uses the simulators and the virtual clock of t_protocol.py.
"""

import contextlib
import struct
import tempfile
from unittest import mock

from checks import check, finish
from sample_presets import cvr_settings, ipd_settings
from simulators import CvrSimulator, IpdSimulator
from t_protocol import (
    CVR_BLOCK_SIZE,
    CVR_ID,
    CVR_IP,
    CVR_OPEN,
    CVR_PRESET_NAME,
    CVR_VOLUME,
    IPD_GAIN,
    IPD_ID,
    IPD_IP,
    IPD_MUTES,
    OneAmp,
    create_open_amp,
    observe,
    raises,
    read_volume,
    run_action,
    scene,
    with_controller,
)

from ampcontrol.formats import cvr
from ampcontrol.formats.ipd_addresses import Block, Member
from ampcontrol.protocol.backups import AutomaticBackups
from ampcontrol.protocol.cvr.device import CvrDevice
from ampcontrol.protocol.cvr.observer import ObservedCvr
from ampcontrol.protocol.ipd.device import IpdDevice
from ampcontrol.protocol.ipd.observer import STANDBY_COMMAND, ObservedIpd
from ampcontrol.server.rig import Rig

ALL = "Alle"
BOTH_TYPES = ("CVR", "IPD")


# ---------- Tools ----------


@contextlib.contextmanager
def cut_off(simulator):
    """The amplifier does not answer any more, like with a pulled plug."""
    if isinstance(simulator, CvrSimulator):
        with mock.patch.object(simulator, "handle", lambda _: []):
            yield
    else:
        with mock.patch("simulators._IpdConnection.handle", lambda *_: b""):
            yield


def open_outputs(simulator):
    """Somebody opens all outputs at the amplifier, or it starts with an older state."""
    if isinstance(simulator, CvrSimulator):
        for channel in range(4):
            simulator.settings[CVR_OPEN + CVR_BLOCK_SIZE * channel] = 1
    else:
        simulator.settings.update(dict.fromkeys(IPD_MUTES, b"\0"))


def set_level(simulator, db):
    """Of the first channel, at the amplifier."""
    if isinstance(simulator, CvrSimulator):
        struct.pack_into("<f", simulator.settings, CVR_VOLUME, db)
    else:
        simulator.settings[IPD_GAIN] = struct.pack(">h", round(db * 100))


def read_level(simulator):
    if isinstance(simulator, CvrSimulator):
        return round(read_volume(simulator), 1)
    return struct.unpack(">h", simulator.settings[IPD_GAIN])[0] / 100


def observe_all(network, amps, seconds):
    for amp in amps:
        observe(network, amp, seconds)


def open_cvr_and_ipd():
    """Simulators of both types with open outputs."""
    simulators = CvrSimulator(cvr_settings(), 0), IpdSimulator(ipd_settings(), 0)
    for simulator in simulators:
        open_outputs(simulator)
        set_level(simulator, 0)
    return simulators


# ---------- Taking back ----------


def test_end_of_event():
    """ "All muted", then quit with the state of the start."""
    for amp_type in BOTH_TYPES:
        simulator, amp, scene_arguments, outputs = create_open_amp(amp_type)
        set_level(simulator, 0)
        with scene(f"{amp_type}: everything back after all muted", **scene_arguments) as network:
            controller = with_controller(amp)
            observe(network, amp, 6)
            controller.set_value(amp.id, "gain/0", -30)
            observe(network, amp, 6)
            louder = controller.describe()["ende_lauter"]
            is_named = len(louder) == 1 and louder[0].endswith("Kanal 1: Pegel −30 → 0 dB")
            check("an open output that gets louder is named", is_named, louder)
            controller.mute_all()
            observe(network, amp, 6)
            louder = controller.describe()["ende_lauter"]
            check("a muted one is not", louder == [], louder)
            amp.reset()
            observe(network, amp, 6)
            check("muted outputs stay muted", not any(outputs()), outputs())
            check("the level is as before", read_level(simulator) == 0, read_level(simulator))


def test_opened_since_the_start():
    simulator, amp, scene_arguments, outputs = create_open_amp("CVR")
    simulator.settings[CVR_OPEN] = 0
    with scene("CVR: muted at the start, opened since", **scene_arguments) as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.mute_group(ALL, False)
        observe(network, amp, 6)
        was_open = all(outputs())
        amp.reset()
        observe(network, amp, 6)
        check("muted again", was_open and outputs() == [False, True, True, True], outputs())


def test_end_while_preparing_standby():
    """Before standby the observer mutes. Cancelling it at the end must not open anything."""
    _, amp, scene_arguments, outputs = create_open_amp("IPD")
    with scene("IPD: everything back while standby is prepared", **scene_arguments) as network:
        with_controller(amp)
        observe(network, amp, 6)
        with mock.patch("ampcontrol.server.rig.DATA", tempfile.mkdtemp()):
            rig = Rig(listens_for_ipds=False)
        rig.amps = [amp]

        def take_back():
            # There is no second thread here that could cancel while the rig waits for it
            with mock.patch.object(type(amp), "is_preparing_standby", mock.PropertyMock()) as p:
                p.side_effect = [True, False]
                with mock.patch.object(amp, "pending_names", lambda: []):
                    rig._reset_values()

        amp.command = STANDBY_COMMAND
        network.at(network.now - 1_000_000 + 5, take_back)
        observe(network, amp, 30)
        check("stays muted", not amp.is_standby and not any(outputs()), outputs())


def test_band_is_off_before_its_level_returns():
    for amp_type in BOTH_TYPES:
        simulator, amp, scene_arguments, _ = create_open_amp(amp_type)
        levels = []
        with scene(f"{amp_type}: a band with an old level", **scene_arguments) as network:
            controller = with_controller(amp)
            observe(network, amp, 6)
            band = amp.band_map[0][0]
            prepare_loud_band(simulator, band)
            observe(network, amp, 6)
            with watched_band(simulator, band, levels):
                controller.change_group_eq(ALL, {"band": 0, "hz": 200, "db": -3, "q": 1})
                observe(network, amp, 6)
                worked = levels and levels[-1] == -3
                amp.reset()
                observe(network, amp, 6)
            check("the band works", worked, levels)
            check("its old level is never audible", max(levels) == 0, levels)
            check("and is back", amp.current["eqdb/0/0"] == 12 and levels[-1] == 0, amp.current)


def test_band_waits_for_its_level():
    simulator, amp, scene_arguments, _ = create_open_amp("IPD")
    levels = []
    with scene("IPD: refuses the level of a band", **scene_arguments) as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        band = amp.band_map[0][0]
        prepare_loud_band(simulator, band)
        observe(network, amp, 6)
        write = simulator.write

        def refuse_level(address, value):
            if address != band_address(Member.DB, band):
                write(address, value)

        refusal = mock.patch.object(simulator, "write", refuse_level)
        with refusal, watched_band(simulator, band, levels):
            controller.change_group_eq(ALL, {"band": 0, "hz": 200, "db": -3, "q": 1})
            observe(network, amp, 10)
        check("the band stays off", levels and max(levels) == 0, levels)


def band_address(member, band):
    return (Block.EQ, member, 0, band)


def cvr_band(simulator, band):
    return cvr.read_raw_filters(bytes(simulator.settings), "in", 0)[band]


def prepare_loud_band(simulator, band):
    """Switched off, but with +12 dB."""
    if isinstance(simulator, IpdSimulator):
        simulator.settings[band_address(Member.DB, band)] = struct.pack(">h", 1200)
        simulator.settings[band_address(Member.ENABLED, band)] = b"\0"
        return
    amp = ObservedCvr(CVR_IP)
    amp.band_map = {0: [band]}
    for name, value in (("eqdb/0/0", 12.0), ("eqtyp/0/0", -1)):
        simulator.handle(amp._build_packet(name, value))


@contextlib.contextmanager
def watched_band(simulator, band, levels):
    """Notes the audible level of the band after every packet."""
    is_ipd = isinstance(simulator, IpdSimulator)
    method = "write" if is_ipd else "handle"
    original = getattr(simulator, method)

    def watch(*arguments):
        answer = original(*arguments)
        if is_ipd:
            is_on = simulator.settings[band_address(Member.ENABLED, band)] == b"\1"
            db = struct.unpack(">h", simulator.settings[band_address(Member.DB, band)])[0] / 100
        else:
            values = cvr_band(simulator, band)
            is_on, db = values.is_on, round(values.db, 1)
        levels.append(db if is_on else 0)
        return answer

    with mock.patch.object(simulator, method, watch):
        yield


# ---------- Groups ----------


def test_regrouping():
    cvr_simulator, ipd_simulator = simulators = open_cvr_and_ipd()
    scene_name = "regrouping keeps the levels"
    with scene(scene_name, {CVR_IP: cvr_simulator}, {IPD_IP: ipd_simulator}) as network:
        amps = [ObservedCvr(CVR_IP), ObservedIpd(IPD_IP)]
        controller = with_controller(*amps)
        observe_all(network, amps, 6)

        def levels():
            observe_all(network, amps, 6)
            return [read_level(simulator) for simulator in simulators]

        controller.set_group_gain(ALL, -30)
        check("lowered", levels() == [-30, -30])
        rest = [
            channel for channel in controller.groups[ALL]["kanaele"] if channel != f"{CVR_ID}/0"
        ]
        controller.set_groups({ALL: rest, "Neu": [f"{CVR_ID}/0"]})
        check("a new group", levels() == [-30, -30], levels())
        gain = controller.groups["Neu"]["gain"]
        check("starts with the level of the old one", gain == -30, gain)
        controller.set_group_gain("Neu", -20)
        check("and can be moved", levels() == [-20, -30], levels())
        controller.set_groups({ALL: [*rest, f"{CVR_ID}/0"]})
        check("into a group with another level", levels() == [-20, -30], levels())
        controller.set_group_gain(ALL, -35)
        check("moves with it from there", levels() == [-25, -35], levels())
        controller.set_groups({ALL: rest})
        check("without group", levels() == [-25, -35], levels())


def test_group_eq_when_regrouping():
    simulator = CvrSimulator(cvr_settings(), 0)
    with scene("regrouping and the group EQ", {CVR_IP: simulator}) as network:
        amp = ObservedCvr(CVR_IP)
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.change_group_eq(ALL, {"band": 0, "hz": 200, "db": -5, "q": 1})
        observe(network, amp, 6)
        settings = bytes(simulator.settings)
        controller.set_groups({"Anders": [f"{CVR_ID}/{channel}" for channel in range(4)]})
        observe(network, amp, 6)
        check("another name changes nothing", bytes(simulator.settings) == settings)
        band = controller.groups["Anders"]["A"][0]
        check("the new group shows the EQ", band["db"] == -5, band)


def test_highest_group_level():
    simulator = CvrSimulator(cvr_settings(), 0, "Rack")
    for channel, db in enumerate((-3.5, -20, -20, -20)):
        struct.pack_into("<f", simulator.settings, CVR_VOLUME + CVR_BLOCK_SIZE * channel, db)
    with scene("group level above the possible", {CVR_IP: simulator}) as network:
        amp = ObservedCvr(CVR_IP)
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.set_group_gain(ALL, -40)
        observe(network, amp, 3)
        text = "Mehr geht nicht, Alle steht auf +3,5 dB: CVR Rack ist am Anschlag"
        is_explained = raises(lambda: controller.set_group_gain(ALL, 12), text)
        observe(network, amp, 3)
        levels = [round(read_volume(simulator, channel), 1) for channel in (0, 1)]
        is_highest = levels == [0, -16.5] and controller.groups[ALL]["gain"] == 3.5
        check("the highest possible level is set", is_highest, levels)
        check("and explained", is_explained)
        steps = len(controller.history.steps)
        raises(lambda: controller.set_group_gain(ALL, 12), "")
        check("no undo step without a change", len(controller.history.steps) == steps)


# ---------- Undo and saved states ----------


def test_undo_of_another_device():
    simulator, amp, scene_arguments, outputs = create_open_amp("CVR")
    with scene("undo of what another device did", **scene_arguments) as network:
        controller = with_controller(amp)
        observe(network, amp, 6)

        def newest():
            return controller.describe()["rueckgaengig"]

        controller.set_value(CVR_ID, "gain/0", -3)
        seen = newest()
        check("names the step", seen["text"] == "CVR Test Kanal 1 Pegel", seen)
        controller.set_value(CVR_ID, "mute/1", 1)
        observe(network, amp, 3)
        is_refused = raises(lambda: controller.undo(seen["nr"], []), "CVR Test Kanal 2 stumm")
        check("refused if somebody did something else", is_refused and not outputs()[1])
        seen = newest()
        check("names what opens", seen["fragen"] == ["CVR Test Kanal 2: stumm → offen"], seen)
        is_refused = raises(lambda: controller.undo(seen["nr"], []), "Inzwischen")
        check("never without the question", is_refused)
        controller.undo(seen["nr"], seen["fragen"])
        observe(network, amp, 3)
        check("then it opens", all(outputs()))
        controller.set_group_gain(ALL, -40)
        seen = newest()["fragen"]
        check("names what gets louder", len(seen) >= 1 and "−" in seen[0], seen)


def test_state_changed_meanwhile():
    simulator, amp, scene_arguments, outputs = create_open_amp("CVR")
    set_level(simulator, 0)
    with scene("loading a saved state", **scene_arguments) as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.save_state("Eins")
        controller.set_value(CVR_ID, "gain/0", -40)
        observe(network, amp, 3)
        shown = controller.compare_state("Eins")
        check("in plain German", shown == ["CVR Test Kanal 1: Pegel −40 → 0 dB"], shown)
        controller.mute_all()
        observe(network, amp, 3)
        new = controller.load_state("Eins", shown)
        observe(network, amp, 3)
        check("not loaded after a change", not any(outputs()) and read_level(simulator) == -40)
        is_first = new and new[0] == "CVR Test Kanal 1, 2, 3, 4: stumm → offen" and len(new) == 2
        check("the new list starts with what opens", is_first, new)
        check("loaded as shown", controller.load_state("Eins", new) is None)
        observe(network, amp, 3)
        check("and arrived", all(outputs()) and read_level(simulator) == 0)


def test_journal():
    _, amp, scene_arguments, _ = create_open_amp("CVR")
    with scene("plain German in the log", **scene_arguments) as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.set_value(CVR_ID, "mute/1", 1)
        text = controller.describe()["log"][-1][1]
        check("mute", text == "CVR Test Kanal 2: offen → stumm", text)


# ---------- Mutes that have not arrived yet ----------


def test_mute_just_before_a_job():
    for amp_type, device_type in (("CVR", CvrDevice), ("IPD", IpdDevice)):
        _, amp, scene_arguments, outputs = create_open_amp(amp_type)
        with scene(f"{amp_type}: all muted just before a job", **scene_arguments) as network:
            rig = OneAmp(amp)
            observe(network, amp, 6)
            device = device_type(amp.ip)
            preset = device.read_preset()
            device.close()
            rig.controller.mute_all()
            fault = run_action(rig, amp, "send", preset=preset, mute="vorher")
            observe(network, amp, 10)
            check("stays muted", not fault and not any(outputs()), (fault, outputs()))


def test_mute_before_a_failing_job():
    for amp_type in BOTH_TYPES:
        simulator, amp, scene_arguments, outputs = create_open_amp(amp_type)
        with scene(f"{amp_type}: a job fails after all muted", **scene_arguments) as network:
            rig = OneAmp(amp)
            observe(network, amp, 6)
            with cut_off(simulator):
                observe(network, amp, 5)
                rig.controller.mute_all()
                fault = run_action(rig, amp, "load", slot=5, mute="stumm")
            was_open = all(outputs())
            observe(network, amp, 20)
            is_muted = fault and was_open and not any(outputs())
            check("muted as soon as it is back", is_muted, (fault, outputs()))


def test_power_cut():
    for amp_type in BOTH_TYPES:
        simulator, amp, scene_arguments, outputs = create_open_amp(amp_type)
        with scene(f"{amp_type}: power cut, then an older state", **scene_arguments) as network:
            controller = with_controller(amp)
            observe(network, amp, 6)
            controller.mute_all()
            controller.set_value(amp.id, "gain/0", -20)
            observe(network, amp, 6)
            with cut_off(simulator):
                observe(network, amp, 10)
                open_outputs(simulator)
                set_level(simulator, 0)
            observe(network, amp, 15)
            is_quiet = not any(outputs()) and read_level(simulator) == -20
            check("muted and quiet again", is_quiet, (outputs(), read_level(simulator)))
            text = amp.describe()["fremd"]
            check("the page says so", "Kanal 2 stumm" in text and "−20 dB" in text, text)
            with cut_off(simulator):
                observe(network, amp, 10)
                set_level(simulator, -30)
            observe(network, amp, 15)
            is_adopted = read_level(simulator) == -30 and amp.wanted["gain/0"] == -30
            check("quieter is adopted", is_adopted, read_level(simulator))
            open_outputs(simulator)
            observe(network, amp, 15)
            is_adopted = all(outputs()) and amp.wanted["mute/0"] == 0
            check("opened by hand while connected is adopted", is_adopted, outputs())


def test_power_cut_and_other_preset():
    simulator, amp, scene_arguments, outputs = create_open_amp("CVR")
    with scene("CVR: power cut, back with another preset", **scene_arguments) as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.mute_all()
        observe(network, amp, 6)
        with cut_off(simulator):
            observe(network, amp, 10)
            open_outputs(simulator)
            simulator.settings[CVR_PRESET_NAME] = b"#07.Other".ljust(32, b"\0")
        observe(network, amp, 10)
        check("muted again", not any(outputs()), outputs())


def test_mute_is_never_given_up():
    simulator, amp, scene_arguments, outputs = create_open_amp("IPD")
    with scene("IPD: takes no mutes for a minute", **scene_arguments) as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        write = simulator.write
        attempts = []

        def refuse_mutes(address, value):
            if address in IPD_MUTES:
                attempts.append(network.now)
            else:
                write(address, value)

        with mock.patch.object(simulator, "write", refuse_mutes):
            controller.mute_all()
            controller.set_value(IPD_ID, "gain/0", -7)
            observe(network, amp, 60)
        later = [time for time in attempts if time > network.now - 30]
        check("tries about every second", 30 <= len(later) <= 70, len(later))
        check("other values still arrive", read_level(simulator) == -7)
        observe(network, amp, 4)
        check("muted as soon as possible", not any(outputs()), outputs())


def main():
    with tempfile.TemporaryDirectory() as folder:
        AutomaticBackups.folder = folder
        for test in (
            test_end_of_event,
            test_opened_since_the_start,
            test_end_while_preparing_standby,
            test_band_is_off_before_its_level_returns,
            test_band_waits_for_its_level,
            test_regrouping,
            test_group_eq_when_regrouping,
            test_highest_group_level,
            test_undo_of_another_device,
            test_state_changed_meanwhile,
            test_journal,
            test_mute_just_before_a_job,
            test_mute_before_a_failing_job,
            test_power_cut,
            test_power_cut_and_other_preset,
            test_mute_is_never_given_up,
        ):
            test()
    finish()


if __name__ == "__main__":
    main()
