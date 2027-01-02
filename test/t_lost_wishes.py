# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Muting wins over everything older, levels never jump, and the group EQ is there only once.

Short sequences that t_random.py has found. Uses the simulators and the clock of t_protocol.py.
"""

import json
import os
import struct
import tempfile
from unittest import mock

from checks import check, finish
from sample_presets import cvr_settings
from simulators import CvrSimulator
from t_protocol import (
    CVR_ID,
    CVR_IP,
    CVR_OPEN,
    CVR_PRESET_NAME,
    IPD_GAIN,
    OneAmp,
    Restarts,
    create_open_amp,
    cvr_outputs,
    observe,
    run_action,
    run_cvrs,
    scene,
    with_controller,
)
from t_stays_quiet import cut_off, open_outputs, read_level, set_level

from ampcontrol.control.controller import Controller
from ampcontrol.errors import UserError
from ampcontrol.protocol import recorder
from ampcontrol.protocol.backups import AutomaticBackups
from ampcontrol.protocol.cvr.observer import ObservedCvr
from ampcontrol.server import amp_actions
from ampcontrol.server.web import RequestHandler

ALL = "Alle"
BOTH_TYPES = ("CVR", "IPD")
IPD_OUTPUT_LINK = (10, 25, 128, 2)
EQ = {"band": 0, "hz": 200, "db": -5, "q": 1}


def start(amp_type, title):
    """(simulator, amplifier, context manager, function: which outputs are open)"""
    simulator, amp, scene_arguments, outputs = create_open_amp(amp_type)
    return simulator, amp, scene(f"{amp_type}: {title}", **scene_arguments), outputs


def own_bands(amp):
    """Levels of the group EQ at the first input, as they are in the amplifier."""
    return [amp.current[f"eqdb/0/{index}"] for index in range(4)]


def audible_bands(simulator, amp):
    """Number of filters with a level at the first input."""
    if amp.amp_type == "IPD":
        levels = [simulator.settings[(5, 0, 0, band)] for band in range(10)]
        return sum(level != b"\0\0" for level in levels)
    offsets = [36 + 85 + 14 * band for band in range(1, 9)]
    return sum(
        simulator.settings[offset] < 128
        and struct.unpack_from("<f", simulator.settings, offset + 1)[0] != 0
        for offset in offsets
    )


# ---------- Muting ----------


def test_mute_while_opening():
    """All muted a few milliseconds after opening, while that is still being confirmed."""
    for amp_type in BOTH_TYPES:
        still_open = []
        for delay_ms in range(0, 60, 3):
            _, amp, context, outputs = start(amp_type, f"muted {delay_ms} ms after opening")
            with context as network:
                controller = with_controller(amp)
                observe(network, amp, 6)
                controller.mute_all()
                observe(network, amp, 6)
                now = network.now - 1_000_000
                network.at(now + 0.05, lambda c=controller: c.mute_group(ALL, False))
                network.at(now + 0.05 + delay_ms / 1000, controller.mute_all)
                observe(network, amp, 15)
                still_open += [delay_ms] if any(outputs()) else []
        check(f"{amp_type}: muted in the end", not still_open, still_open)


def test_mute_that_seems_to_be_there():
    """Somebody opened the outputs, and the program has not read that yet."""
    for amp_type in BOTH_TYPES:
        simulator, amp, context, outputs = start(amp_type, "opened by hand, then all muted")
        with context as network:
            controller = with_controller(amp)
            observe(network, amp, 6)
            controller.mute_all()
            observe(network, amp, 8)
            open_outputs(simulator)
            controller.mute_all()
            observe(network, amp, 15)
            check("muted", not any(outputs()), outputs())


def test_mute_several_amps():
    """One amplifier does not answer. The others must not wait for it."""
    simulators = {f"10.0.0.{i}": CvrSimulator(cvr_settings(), 0) for i in range(1, 7)}
    for simulator in simulators.values():
        open_outputs(simulator)
    with scene("CVR: six amplifiers, all muted", simulators) as network:
        amps = [ObservedCvr(ip) for ip in simulators]
        controller = with_controller(*amps)
        run_cvrs(network, amps, 5)
        duration = []

        def look():
            if any(any(cvr_outputs(simulator)) for simulator in simulators.values()):
                network.at(network.now - 1_000_000 + 0.005, look)
            else:
                duration.append(network.now - start_time)

        start_time = network.now + 0.1
        network.at(start_time - 1_000_000, lambda: (controller.mute_all(), look()))
        run_cvrs(network, amps, 5)
        check("within 0.1 s", duration and duration[0] < 0.1, duration)
        unwanted = [network.log[i] for i in range(len(network.log)) if network.log[i][1] != "send"]
        check("no new connections", not [e for e in unwanted if e[0] > 1], unwanted[-3:])


def test_not_opened_any_more():
    """Muted while several outputs are being opened: the rest does not open any more."""
    simulator, amp, context, outputs = start("CVR", "muted between two packets")
    with context as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.mute_all()
        observe(network, amp, 3)
        opened = []
        original = simulator.handle

        def handle(data):
            before = outputs()
            answer = original(data)
            if outputs() != before and not opened:
                controller.mute_all()
            if sum(outputs()) > sum(before):
                opened.append(network.now)
            return answer

        with mock.patch.object(simulator, "handle", handle):
            controller.mute_group(ALL, False)
            observe(network, amp, 3)
        check("only the first one opened", len(opened) == 1, opened)
        check("muted in the end", not any(outputs()), outputs())


def test_newcomer_is_muted():
    for amp_type in BOTH_TYPES:
        simulator, amp, context, outputs = start(amp_type, "appears after all muted")
        with context as network:
            controller = with_controller(amp)
            with cut_off(simulator):
                observe(network, amp, 5)
                controller.mute_all()
            observe(network, amp, 20)
            check("muted, too", not any(outputs()), outputs())
            text = amp.describe()["fremd"]
            check("and the page says so", "Alles stumm" in text, text)
            controller.open_again()
            observe(network, amp, 10)
            check("open again opens it", all(outputs()), outputs())
            late = type(amp)(amp.ip)
            controller.add_amp(late)
            observe(network, late, 10)
            check("the next one stays open", all(outputs()), outputs())


def test_back_up_in_standby():
    """Backing up promises that the outputs are muted afterwards."""
    _, amp, context, outputs = start("CVR", "backed up in standby, then switched on")
    with context as network:
        rig = OneAmp(amp)
        observe(network, amp, 3)
        run_action(rig, amp, "power", turn_on=False)
        run_action(rig, amp, "back_up", folder=AutomaticBackups.folder)
        observe(network, amp, 3)
        run_action(rig, amp, "power", turn_on=True)
        observe(network, amp, 10)
        check("muted", not any(outputs()), outputs())


def test_open_again_knows_the_preset():
    simulator, amp, context, outputs = start("CVR", "open again after another preset")
    with context as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.mute_all()
        observe(network, amp, 3)
        simulator.settings[CVR_PRESET_NAME] = b"#07.Other".ljust(32, b"\0")
        observe(network, amp, 3)
        controller.mute_all()
        observe(network, amp, 3)
        controller.open_again()
        observe(network, amp, 3)
        check("opens nothing of the old preset", not any(outputs()), outputs())


def test_opening_right_after_another_preset():
    for amp_type in BOTH_TYPES:
        simulator, amp, context, outputs = start(amp_type, "opened right after another preset")
        with context as network:
            controller = with_controller(amp)
            observe(network, amp, 6)
            controller.mute_all()
            observe(network, amp, 6)

            def load_and_open(simulator=simulator, controller=controller):
                if isinstance(simulator, CvrSimulator):
                    simulator.settings[CVR_PRESET_NAME] = b"#07.Other".ljust(32, b"\0")
                else:
                    simulator.preset_name = b"Other".ljust(16)
                controller.open_again()

            network.at(network.now - 1_000_000 + 0.1, load_and_open)
            observe(network, amp, 10)
            check("nothing of the new preset opens", not any(outputs()), outputs())


def test_open_again_after_a_change_by_hand():
    simulator, amp, context, outputs = start("CVR", "open again after a mute by hand")
    with context as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.mute_all()
        observe(network, amp, 3)
        for is_open in (1, 0):
            simulator.settings[CVR_OPEN] = is_open
            observe(network, amp, 3)
        controller.open_again()
        observe(network, amp, 3)
        check("this one stays muted", outputs() == [False, True, True, True], outputs())


# ---------- Levels ----------


def test_saved_state_of_another_preset():
    simulator, amp, context, _ = start("CVR", "saved state, other preset, group level")
    set_level(simulator, 0)
    with context as network:
        controller = with_controller(amp)
        observe(network, amp, 3)
        controller.set_group_gain(ALL, -10)
        observe(network, amp, 3)
        controller.save_state("Eins")
        simulator.settings[CVR_PRESET_NAME] = b"#07.Other".ljust(32, b"\0")
        set_level(simulator, -30)
        observe(network, amp, 3)
        controller.load_state("Eins", controller.compare_state("Eins"))
        controller.set_group_gain(ALL, -11)
        observe(network, amp, 3)
        check("one step down, no jump", read_level(simulator) == -31, read_level(simulator))


def test_saved_eq_and_left_out_amp():
    """An amplifier that is left out gets no filter of the saved state, the page offers it."""
    simulator, amp, context, _ = start("CVR", "saved state with EQ, other preset")
    with context as network:
        controller = with_controller(amp)
        observe(network, amp, 3)
        controller.change_group_eq(ALL, EQ)
        observe(network, amp, 3)
        controller.save_state("Eins")
        amp.reset()
        observe(network, amp, 3)
        simulator.settings[CVR_PRESET_NAME] = b"#07.Other".ljust(32, b"\0")
        observe(network, amp, 3)
        before = audible_bands(simulator, amp)
        controller.load_state("Eins", controller.compare_state("Eins"))
        observe(network, amp, 3)
        check("nothing was sent", audible_bands(simulator, amp) == before)
        check("but it is offered", amp.needs_group_eq)


def test_undo_of_a_saved_state():
    """The saved state left the amplifier out, but took away the group EQ. Undo brings it back."""
    simulator, amp, context, _ = start("CVR", "undo of a saved state without EQ")
    with context as network:
        controller = with_controller(amp)
        observe(network, amp, 3)
        controller.save_state("Eins")
        simulator.settings[CVR_PRESET_NAME] = b"#07.Other".ljust(32, b"\0")
        observe(network, amp, 3)
        controller.change_group_eq(ALL, EQ)
        observe(network, amp, 3)
        before = audible_bands(simulator, amp)
        controller.load_state("Eins", controller.compare_state("Eins"))
        observe(network, amp, 3)
        check("the group EQ is gone", audible_bands(simulator, amp) != before)
        newest = controller.describe()["rueckgaengig"]
        controller.undo(newest["nr"], newest["fragen"])
        observe(network, amp, 3)
        check("the group EQ is back", audible_bands(simulator, amp) == before)


def take_back_while_sending(amp, name, value):
    """Somebody wants another value exactly while the first one is on its way."""
    send = amp.start_sending
    was_taken_back = []

    def start_sending(sent_name, sent_value):
        is_sending = send(sent_name, sent_value)
        if sent_name == name and not was_taken_back:
            was_taken_back.append(True)
            amp.set_wanted(name, value)
        return is_sending

    amp.start_sending = start_sending


def test_undo_before_the_answer():
    """The first value must not come back as if somebody had set it at the amplifier."""
    for amp_type in ("CVR", "IPD"):
        _, amp, context, _ = start(amp_type, "level taken back at once")
        with context as network:
            controller = with_controller(amp)
            observe(network, amp, 3)
            before = amp.current["gain/0"]
            take_back_while_sending(amp, "gain/0", before)
            controller.set_value(f"{amp_type} {amp.ip}", "gain/0", before - 10)
            observe(network, amp, 5)
            check("the first level is back", amp.current["gain/0"] == before, amp.current)
            check("nobody else is blamed", amp.wanted["gain/0"] == before, amp.wanted)


def test_mutes_of_a_job_and_another_preset():
    """Mutes that were kept for the time after standby belong to the preset of that time."""
    _, amp, context, _ = start("IPD", "another preset after standby by a job")
    with context as network:
        observe(network, amp, 6)
        amp.mutes_before_job = {"mute/0": 0, "mute/1": 0}
        amp.forget_values()
        check("they are forgotten", not amp.mutes_before_job, amp.mutes_before_job)


def test_eq_right_after_another_preset():
    """The EQ arrives in the new preset before its name is read. That is not a renamed preset."""
    _, amp, context, _ = start("CVR", "group EQ right after another preset")
    with context as network:
        controller = with_controller(amp)
        observe(network, amp, 3)
        controller.change_group_eq(ALL, EQ)
        observe(network, amp, 3)
        levels = {**amp.current, "gain/0": amp.current["gain/0"] - 6}
        check("saved with another name", amp.was_only_renamed(dict(amp.current)))
        check("another preset has other levels", not amp.was_only_renamed(levels))


def test_same_preset_again():
    """It looks like a change by hand, and must not make the end louder than the start."""
    for amp_type in BOTH_TYPES:
        simulator, amp, context, _ = start(amp_type, "the same preset once more")
        if amp_type == "IPD":
            simulator.settings[IPD_OUTPUT_LINK] = b"\0"  # The other channel has another level
        set_level(simulator, -20)
        with context as network:
            controller = with_controller(amp)
            observe(network, amp, 6)
            controller.set_group_gain(ALL, -15)
            observe(network, amp, 6)
            set_level(simulator, -20)
            observe(network, amp, 10)
            amp.reset()
            observe(network, amp, 6)
            check("not louder than before", read_level(simulator) == -20, read_level(simulator))


def test_state_while_sending():
    simulator, amp, context, _ = start("CVR", "a saved state right after a change")
    set_level(simulator, -10)
    with context as network:
        controller = with_controller(amp)
        observe(network, amp, 3)
        controller.save_state("Eins")
        controller.set_value(CVR_ID, "gain/0", -1)
        controller.load_state("Eins", controller.compare_state("Eins"))
        observe(network, amp, 3)
        check("the level of the state counts", read_level(simulator) == -10)
        controller.set_value(CVR_ID, "gain/0", -25)
        controller.save_state("Zwei")
        controller.set_value(CVR_ID, "gain/0", -5)
        controller.load_state("Zwei", controller.compare_state("Zwei"))
        observe(network, amp, 3)
        check("saved as wanted", read_level(simulator) == -25, read_level(simulator))


def test_lowest_level():
    simulator, amp, context, _ = start("IPD", "changed by hand at the lowest level")
    simulator.settings[IPD_OUTPUT_LINK] = b"\0"
    set_level(simulator, -37)
    with context as network:
        controller = with_controller(amp)
        observe(network, amp, 6)
        controller.set_group_gain(ALL, -25)
        observe(network, amp, 6)
        set_level(simulator, -11)
        observe(network, amp, 10)
        controller.set_group_gain(ALL, -26)
        observe(network, amp, 6)
        level = struct.unpack(">h", simulator.settings[IPD_GAIN])[0] / 100
        check("one step, no jump", level == -12, level)


# ---------- Group EQ ----------


def test_eq_after_failed_job():
    for amp_type in BOTH_TYPES:
        simulator, amp, context, _ = start(amp_type, "a job fails, the group EQ is still there")
        with context as network:
            rig = OneAmp(amp)
            observe(network, amp, 6)
            before = audible_bands(simulator, amp)
            rig.controller.change_group_eq(ALL, EQ)
            observe(network, amp, 10)
            with cut_off(simulator):
                fault = run_action(rig, amp, "load", slot=5, mute="stumm")
            observe(network, amp, 15)
            check("it is known", fault and not amp.needs_group_eq, fault)
            rig.controller.send_eq_again()
            observe(network, amp, 10)
            count = audible_bands(simulator, amp) - before
            check("only once", count == 1 and own_bands(amp) == [-5, 0, 0, 0], count)
            amp.reset()
            observe(network, amp, 10)
            check("nothing is left over", audible_bands(simulator, amp) == before)


def test_eq_in_a_preset():
    for amp_type in BOTH_TYPES:
        simulator, amp, context, _ = start(amp_type, "a preset that contains the group EQ")
        with context as network:
            rig = OneAmp(amp)
            observe(network, amp, 6)
            before = audible_bands(simulator, amp)
            rig.controller.change_group_eq(ALL, EQ)
            observe(network, amp, 10)
            preset = read_preset(rig, amp)
            run_action(rig, amp, "send", preset=preset, mute="vorher")
            observe(network, amp, 15)
            rig.controller.send_eq_again()
            observe(network, amp, 10)
            check("only once", audible_bands(simulator, amp) == before + 1)


def read_preset(rig, amp):
    return amp_actions.run(rig, (amp.amp_type, amp.ip), "read", lambda *_: None)


def test_eq_changed_while_off():
    simulator = CvrSimulator(cvr_settings(), 0)
    with scene("CVR: EQ changed by hand while the program is off", {CVR_IP: simulator}) as network:
        program = Restarts(network, simulator)
        before = program.levels()
        program.set_level(-6)
        program.observe()
        band = program.amp.band_map[0][0]
        struct.pack_into("<f", simulator.settings, 36 + 85 + 14 * band + 1, -5.5)
        program.start()
        check("the page tells that it differs", program.amp.is_eq_changed_outside)
        program.controller.send_eq_again()
        program.observe()
        check("only once", program.levels() == [*before, -6], program.levels())


def test_undo_after_another_preset():
    simulator = CvrSimulator(cvr_settings(), 0)
    with scene("CVR: undo of an EQ that was sent again", {CVR_IP: simulator}) as network:
        program = Restarts(network, simulator)
        settings = bytes(simulator.settings)
        before = program.levels()
        program.set_level(-6)
        program.observe()
        simulator.settings = bytearray(settings)
        simulator.settings[CVR_PRESET_NAME] = b"#07.Other".ljust(32, b"\0")
        program.observe()
        program.controller.send_eq_again()
        program.observe()
        newest = program.controller.describe()["rueckgaengig"]
        program.controller.undo(newest["nr"], newest["fragen"])
        program.observe()
        is_flat = program.shown_level() == 0 and program.levels() == before
        check("flat in the page and in the amplifier", is_flat, program.levels())


# ---------- Groups ----------


def test_members_of_the_group():
    simulators = {CVR_IP: CvrSimulator(cvr_settings(), 0), "10.0.0.2": None}
    simulators["10.0.0.2"] = CvrSimulator(cvr_settings(), 0)
    with scene("an amplifier is found before undo", simulators) as network:
        folder = tempfile.mkdtemp()
        controller = Controller(folder)
        first, second = (ObservedCvr(ip) for ip in simulators)
        controller.add_amp(first)
        run_cvrs(network, [first], 3)
        controller.set_group_gain(ALL, -3)
        controller.add_amp(second)
        run_cvrs(network, [first, second], 3)
        newest = controller.describe()["rueckgaengig"]
        controller.undo(newest["nr"], newest["fragen"])
        check("it stays in the group", len(controller.groups[ALL]["kanaele"]) == 8)
        kept = controller.groups[ALL]["kanaele"][1:]
        controller.set_groups({ALL: kept})
        controller = Controller(folder)
        for amp in (ObservedCvr(CVR_IP), ObservedCvr("10.0.0.2"), ObservedCvr("10.0.0.3")):
            controller.add_amp(amp)
        members = controller.groups[ALL]["kanaele"]
        check("a removed channel does not come back", f"{CVR_ID}/0" not in members, members)
        check("new amplifiers join", "CVR 10.0.0.3/0" in members, members)


# ---------- Files and answers ----------


def write(folder, name, content):
    os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as file:
        file.write(content)


def test_damaged_files():
    folder = tempfile.mkdtemp()
    damaged = '{"Alle": ["CVR 10.0.0.1/0"'
    write(folder, "gruppen.json", damaged)
    controller = Controller(folder)
    names = [name for name in os.listdir(folder) if name.startswith("gruppen.json.")]
    check("damaged groups are kept aside", len(names) == 1 and list(controller.groups) == [ALL])
    with open(os.path.join(folder, names[0]), encoding="utf-8") as file:
        check("with their content", file.read() == damaged)
    write(folder, "gruppen.json", '{"Alle": ["x", 5]}')
    check("wrong channels are refused", Controller(folder).groups[ALL]["kanaele"] == [])
    entry = {"baender": {"0": None}, "werte": {}, "start": {}}
    write(folder, "gruppen_eq.json", json.dumps({"gruppen": {}, "amps": {CVR_ID: entry}}))
    controller = Controller(folder)
    check("a wrong band map is ignored", controller._eq_memory.recall_amp(CVR_ID) is None)
    write(folder, "staende/Kaputt.json", json.dumps({"gruppen": {ALL: 5}, "amps": {}}))
    try:
        controller.compare_state("Kaputt")
        text = ""
    except UserError as error:
        text = str(error)
    check("a damaged state is refused", "beschädigt" in text, text)


def test_recorder_goes_on():
    class Seconds:
        """Event that is set after some rounds."""

        rounds = 0

        def wait(self, _):
            self.rounds += 1
            return self.rounds > 4

    controller = with_controller()
    seconds = Seconds()
    with mock.patch.object(controller, "write_files", side_effect=ValueError("wrong")):
        recorder.record(lambda: [ObservedCvr(CVR_IP)], controller, tempfile.mkdtemp(), seconds)
    texts = [text for _, text in controller.describe()["log"]]
    is_told_once = len([text for text in texts if "wrong" in text]) == 1
    check("the recorder survives a fault", seconds.rounds == 5 and is_told_once, texts)


def main():
    check("small answers are sent at once", RequestHandler.disable_nagle_algorithm)
    with tempfile.TemporaryDirectory() as folder:
        AutomaticBackups.folder = folder
        for test in (
            test_mute_while_opening,
            test_mute_that_seems_to_be_there,
            test_mute_several_amps,
            test_not_opened_any_more,
            test_newcomer_is_muted,
            test_back_up_in_standby,
            test_open_again_knows_the_preset,
            test_opening_right_after_another_preset,
            test_open_again_after_a_change_by_hand,
            test_saved_state_of_another_preset,
            test_saved_eq_and_left_out_amp,
            test_undo_of_a_saved_state,
            test_undo_before_the_answer,
            test_mutes_of_a_job_and_another_preset,
            test_eq_right_after_another_preset,
            test_same_preset_again,
            test_state_while_sending,
            test_lowest_level,
            test_eq_after_failed_job,
            test_eq_in_a_preset,
            test_eq_changed_while_off,
            test_undo_after_another_preset,
            test_members_of_the_group,
            test_damaged_files,
            test_recorder_goes_on,
        ):
            test()
    finish()


if __name__ == "__main__":
    main()
