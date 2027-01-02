# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The amplifier protocol against simulators with a virtual clock: hours pass within seconds.

Packets get lost and are refused, somebody changes values by hand, amplifiers disappear. Every
packet is checked: only what is needed may ever be sent to an amplifier.
"""

import contextlib
import copy
import json
import os
import struct
import tempfile
from unittest import mock

from checks import check, finish
from sample_presets import cvr_settings, ipd_settings
from simulators import CvrSimulator, IpdSimulator
from virtual_network import VirtualNetwork

from ampcontrol.control.controller import Controller
from ampcontrol.control.eq_memory import EqMemory
from ampcontrol.control.mute_memory import MuteMemory
from ampcontrol.control.saved_states import SavedStates
from ampcontrol.errors import UserError
from ampcontrol.formats import cvr
from ampcontrol.formats.files import open_file
from ampcontrol.protocol import recorder
from ampcontrol.protocol.backups import AutomaticBackups, back_up_amp, restore_amp
from ampcontrol.protocol.cvr.connection import CvrConnection
from ampcontrol.protocol.cvr.device import CvrDevice
from ampcontrol.protocol.cvr.loudness import largest_increase
from ampcontrol.protocol.cvr.observer import ObservedCvr, observe_cvrs
from ampcontrol.protocol.cvr.packets import build_load_slot, build_query, build_save_slot
from ampcontrol.protocol.environment import environment
from ampcontrol.protocol.ipd.device import IpdDevice
from ampcontrol.protocol.ipd.frames import write_packet
from ampcontrol.protocol.ipd.observer import (
    POWER_ON_COMMAND,
    STANDBY_COMMAND,
    ObservedIpd,
)
from ampcontrol.protocol.observed_amp import CHANGES_PRESET, UNKNOWN
from ampcontrol.server import amp_actions

CVR_IP = "10.0.0.1"
OTHER_CVR_IP = "10.0.0.2"
IPD_IP = "10.0.0.3"
CVR_ID = f"CVR {CVR_IP}"
IPD_ID = f"IPD {IPD_IP}"

# Offsets as measured at the amplifiers, independent of ampcontrol/formats
CVR_BLOCK_SIZE = 515
CVR_VOLUME = 36 + 369
CVR_OPEN = 36 + 48
CVR_PRESET_NAME = slice(2160, 2192)
IPD_GAIN = (0, 0, 128, 0)
IPD_MUTES = ((7, 14, 128, 0), (7, 14, 129, 0))

ALLOWED_CVR_QUERIES = {0x00, 0x06, 0x0F, 0x11, 0x1B, 0x3B}
ALLOWED_CVR_SETTINGS = {
    *(0x08, 0x09, 0x0A, 0x0C, 0x0E, 0x0F, 0x11, 0x12, 0x1E, 0x1F, 0x20, 0x22, 0x24, 0x25, 0x26),
    *(0x27, 0x28, 0x29, 0x2A, 0x3B, 0x3C, 0x45, 0x4D),
}
CVR_SLOT_COMMAND = 0x3B
CVR_DELETE_ALL = 3


# ---------- Tools ----------


def is_allowed_cvr_packet(packet):
    if len(packet) == 10:  # Acknowledgement
        return True
    message = packet[10:]
    function, control = message[1:3]
    if packet[4] < 1:  # The amplifier hangs at a part count of 0
        return False
    if function == CVR_SLOT_COMMAND and message[10] >= CVR_DELETE_ALL:
        return False
    return function in (ALLOWED_CVR_SETTINGS if control == 1 else ALLOWED_CVR_QUERIES)


@contextlib.contextmanager
def scene(name, cvrs=None, ipds=None):
    """Runs against these simulators and checks all packets afterwards."""
    network = VirtualNetwork(cvrs, ipds)
    environment.connect_cvr = lambda: CvrConnection(45454, 45455)
    print(f"-- {name}")
    with network.installed():
        yield network
    simulators = [*(cvrs or {}).values(), *(ipds or {}).values()]
    violations = [simulator.violations for simulator in simulators if simulator.violations]
    packets = [
        content for _, kind, ip, content in network.log if kind == "send" and ip in (cvrs or {})
    ]
    forbidden = [packet.hex() for packet in packets if not is_allowed_cvr_packet(packet)]
    check("nothing forbidden was sent", not violations and not forbidden, violations or forbidden)


def raises(action, text):
    try:
        action()
    except (UserError, ValueError) as error:
        return text in str(error)
    return False


def comparable(preset):
    ignored = ("basis", "aus_amp", "name", "kopplung")  # Channels that differ get unlinked
    return {key: value for key, value in preset.items() if key not in ignored}


def edited(preset):
    preset = copy.deepcopy(preset)
    for index, channel in enumerate(preset["kanaele"]):
        channel["delay"] = 1.5 + index
        channel["invert"] = True
        band = {"an": True, "typ": "Glocke", "hz": 200.0 * (index + 1), "db": -3.5, "q": 2.0}
        channel["eq"][0] = dict(band)
        channel["ein"]["eq"][1] = dict(band)
    return preset


class StopAfter:
    """Event that is set at a time of the virtual clock."""

    def __init__(self, network, seconds):
        self._network = network
        self._end = network.now + seconds

    def is_set(self):
        return self._network.now >= self._end

    def wait(self, seconds):
        self._network.sleep(seconds)
        return self.is_set()


def run_cvrs(network, amps, seconds):
    connection = CvrConnection(45454, 45455)
    observe_cvrs(lambda: amps, lambda: connection, StopAfter(network, seconds))


def run_ipd(network, amp, seconds):
    def end():
        amp.is_ended = True

    amp.is_ended = False
    network.at(network.now - 1_000_000 + seconds, end)
    amp.run()


def with_controller(*amps):
    controller = Controller(tempfile.mkdtemp())
    for amp in amps:
        controller.add_amp(amp)
    return controller


# ---------- Building packets ----------


def test_forbidden_packets():
    for function in (0x01, 0x02, 0x3C, 0x50):
        check(f"CVR query {function:#x} refused", raises(lambda f=function: build_query(f), "not"))
    for slot in (0, 41, "1", None):
        check(f"CVR slot {slot} refused", raises(lambda s=slot: build_load_slot(s), "slot"))
    check("CVR slot without name refused", raises(lambda: build_save_slot(3, b""), "name"))
    firmware, factory_reset, password = (11, 26, 0, 14), (11, 26, 0, 23), (9, 28, 0, 0)
    for address in (firmware, factory_reset, password, (255, 1, 0, 0), (13, 30, 0, 0)):
        refused = raises(lambda a=address: write_packet(a, b"\1"), "not allowed")
        check(f"IPD address {address} refused", refused)


# ---------- Jobs ----------


def read_backup(name):
    with open(os.path.join(AutomaticBackups.folder, name), "rb") as file:
        return open_file(name, file.read())["preset"]


def check_mutes_while_writing(device, preset, output_is_open):
    """A half written preset must never be heard."""
    device.send_preset(preset, mute="preset")
    opened = []

    def watch(text, _progress=0):
        if text.startswith("Schreiben"):
            opened.append(any(output_is_open()))

    other = copy.deepcopy(preset)
    for channel in other["kanaele"]:
        channel["delay"] += 1
    device.report = watch
    device.send_preset(other, mute="vorher")
    device.report = lambda *_: None
    check("muted while writing", opened and not any(opened), opened)
    check("open again afterwards", all(output_is_open()))


def test_whole_amp():
    """Without packet loss: a lost command to save is reported, not repeated."""
    cvr, ipd = CvrSimulator(cvr_settings(), 0), IpdSimulator(ipd_settings(), 0)
    with scene("back up and restore a whole amplifier", {CVR_IP: cvr}, {IPD_IP: ipd}):
        for device in (CvrDevice(CVR_IP), IpdDevice(IPD_IP)):
            preset = edited(device.read_preset())
            device.save_slot(preset, 9, "Ten")
            check_whole_amp(device, preset)
            device.close()


def check_whole_amp(device, preset):
    name = back_up_amp(device, folder=AutomaticBackups.folder)["datei"]
    with open(os.path.join(AutomaticBackups.folder, name), encoding="utf-8") as file:
        backup = json.load(file)
    other = copy.deepcopy(preset)
    other["kanaele"][0]["delay"] = 9.0
    device.save_slot(other, 9, "X", replaced_name="Ten")
    result = restore_amp(device, backup=backup, slots=[9])
    check("slot restored", result == {"gut": [9], "fehler": [], "offen": []}, result)
    is_back = device.read_slot_names()[8] == "Ten"
    loaded = comparable(device.load_slot(9, mute="stumm"))
    check("with its name and content", is_back and loaded == comparable(preset))


def check_jobs(device_type, ip, simulator, output_is_open):
    """output_is_open() -> for each output whether it is open in the simulator."""
    device = device_type(ip)
    preset = edited(device.read_preset())
    for channel in preset["kanaele"]:
        channel["offen"] = True
    before = comparable(device.read_preset())
    result = device.send_preset(preset, mute="stumm")
    check("sent and read back", result["geschrieben"] > 0, result)
    check("the state before is stored", comparable(read_backup(result["sicherung"])) == before)
    check("muted afterwards", not any(output_is_open()), output_is_open())
    device.save_slot(preset, 9, "Nine")
    check("saved", device.read_slot_names()[8] == "Nine")
    check("muted after saving", not any(output_is_open()), output_is_open())
    occupied = raises(lambda: device.save_slot(preset, 9, "Ten"), "belegt")
    check("an occupied slot is not overwritten", occupied)
    result = device.save_slot(preset, 9, "Ten", replaced_name="Nine")
    stored = read_backup(result["alt"])
    check("the replaced slot is stored", comparable(stored) == comparable(preset))
    check("but if the user agreed", device.read_slot_names()[8] == "Ten")
    loaded = device.load_slot(9, mute="stumm")
    check("loaded like saved", comparable(loaded) == comparable(preset))
    check("muted after loading", not any(output_is_open()), output_is_open())
    device.send_preset(preset, mute="preset")
    check("open as in the preset", all(output_is_open()), output_is_open())
    check("standby", device.switch_power(turn_on=False) == {"an": False} and simulator.is_standby)
    check("on again", device.switch_power(turn_on=True) == {"an": True})
    check("and muted", not any(output_is_open()), output_is_open())
    check_mutes_while_writing(device, preset, output_is_open)
    device.change_device(name="Rack 3")
    check("new name", device.change_device()["name"] == "Rack 3")
    device.close()


def cvr_outputs(simulator):
    return [simulator.settings[CVR_OPEN + CVR_BLOCK_SIZE * channel] for channel in range(4)]


def ipd_outputs(simulator):
    return [simulator.settings[address] == b"\0" for address in IPD_MUTES]


def test_cvr_jobs():
    for loss in (0, 0.2):
        simulator = CvrSimulator(cvr_settings(), loss)
        with scene(f"CVR jobs, {loss:.0%} of the packets get lost", {CVR_IP: simulator}):
            check_jobs(CvrDevice, CVR_IP, simulator, lambda s=simulator: cvr_outputs(s))


def test_ipd_jobs():
    for refusals in (0, 0.4):
        simulator = IpdSimulator(ipd_settings(), refusals)
        with scene(f"IPD jobs, {refusals:.0%} are refused", ipds={IPD_IP: simulator}):
            check_jobs(IpdDevice, IPD_IP, simulator, lambda s=simulator: ipd_outputs(s))


def test_locked_ipd():
    simulator = IpdSimulator(ipd_settings())
    simulator.rights = 0
    before = dict(simulator.settings)
    with scene("locked IPD preset", ipds={IPD_IP: simulator}):
        device = IpdDevice(IPD_IP)
        preset = edited(device.read_preset())
        locked = raises(lambda: device.send_preset(preset, mute="stumm"), "gesperrt")
        check("nothing is written", locked and simulator.settings == before)


def test_missing_amps():
    with scene("missing amplifiers"):
        for device in (CvrDevice(CVR_IP), IpdDevice(IPD_IP)):
            missing = raises(device.read_preset, device.amp_type)
            check(f"{device.amp_type}: the user is told", missing)


# ---------- Observation of the CVR ----------


def read_volume(simulator, channel=0):
    return struct.unpack_from("<f", simulator.settings, CVR_VOLUME + CVR_BLOCK_SIZE * channel)[0]


def test_cvr_values():
    simulator = CvrSimulator(cvr_settings(), 0.1)
    with scene("CVR: values and changes by hand", {CVR_IP: simulator}) as network:
        amp = ObservedCvr(CVR_IP)
        controller = with_controller(amp)
        run_cvrs(network, [amp], 5)
        check("name and settings", amp.name == "Test" and amp.is_ready, amp.describe())
        controller.set_value(CVR_ID, "gain/0", -7.3)
        run_cvrs(network, [amp], 5)
        check("wanted value arrives", abs(read_volume(simulator) + 7.3) < 0.001)
        check("nothing is pending", not amp.describe()["warten"], amp.describe()["warten"])
        struct.pack_into("<f", simulator.settings, CVR_VOLUME, -12.5)
        run_cvrs(network, [amp], 5)
        check("a change by hand is not overwritten", read_volume(simulator) == -12.5)
        check("but shown", amp.wanted["gain/0"] == -12.5 and amp.describe()["fremd"])
        controller.set_value(CVR_ID, "gain/1", 9)
        run_cvrs(network, [amp], 5)
        check("never above 0 dB", read_volume(simulator, 1) == 0, read_volume(simulator, 1))
        controller.set_keeps_own_values(True)
        struct.pack_into("<f", simulator.settings, CVR_VOLUME, 0.0)
        run_cvrs(network, [amp], 5)
        check("except in the mode for that", read_volume(simulator) == -12.5)


def test_other_preset():
    simulator = CvrSimulator(cvr_settings(), 0)
    with scene("CVR: somebody loads another preset", {CVR_IP: simulator}) as network:
        amp = ObservedCvr(CVR_IP)
        controller = with_controller(amp)
        run_cvrs(network, [amp], 3)
        controller.set_value(CVR_ID, "gain/0", -7)
        controller.change_group_eq("Alle", {"band": 0, "hz": 100, "db": -5, "q": 1})
        run_cvrs(network, [amp], 3)
        simulator.settings = bytearray(cvr_settings())
        simulator.settings[CVR_PRESET_NAME] = b"#07.Other".ljust(32, b"\0")
        loaded = bytes(simulator.settings)
        run_cvrs(network, [amp], 10)
        check("nothing is sent by itself", bytes(simulator.settings) == loaded)
        check("the group EQ is offered again", amp.needs_group_eq and not amp.wanted, amp.wanted)


def test_group_level_at_the_limits():
    simulator = CvrSimulator(cvr_settings(), 0)
    struct.pack_into("<f", simulator.settings, CVR_VOLUME, 6.0)
    struct.pack_into("<f", simulator.settings, CVR_VOLUME + CVR_BLOCK_SIZE, -30.0)
    with scene("CVR: group level at the limits", {CVR_IP: simulator}) as network:
        amp = ObservedCvr(CVR_IP)
        controller = with_controller(amp)
        run_cvrs(network, [amp], 3)

        def level_after(gain):
            controller.set_group_gain("Alle", gain)
            run_cvrs(network, [amp], 3)
            return [round(read_volume(simulator, channel), 1) for channel in (0, 1)]

        check("a preset above 0 dB does not drop", level_after(-1) == [5, -31])
        check("and gets back", level_after(0) == [6, -30])
        check("but not louder", raises(lambda: level_after(1), "am Anschlag"))
        check("lowest level", level_after(-55) == [-49, -80])
        check("one step up is possible", level_after(-54) == [-48, -80])
        check("the balance comes back", level_after(0) == [6, -30])


def test_missing_cvr_keeps_its_name():
    simulator = CvrSimulator(cvr_settings(), 0, "Rack 1")
    present = CvrSimulator(cvr_settings(), 0, "Rack 2")
    with scene("CVR disappears", {CVR_IP: simulator, OTHER_CVR_IP: present}) as network:
        amp, other = ObservedCvr(CVR_IP), ObservedCvr(OTHER_CVR_IP)
        run_cvrs(network, [amp, other], 3)
        with mock.patch.object(simulator, "handle", lambda _: []):
            run_cvrs(network, [amp, other], 20)
            check("it is reported", amp.fault and amp.name == UNKNOWN)
            check("the last name is known", amp.known_name == "Rack 1", amp.known_name)
            check("the other one goes on", network.now - other.last_seen < 1.5)
        run_cvrs(network, [amp, other], 10)
        check("it comes back", amp.name == "Rack 1" and not amp.fault, amp.fault)


# ---------- Observation of the IPD ----------


def test_ipd_values():
    simulator = IpdSimulator(ipd_settings(), 0.3)
    with scene("IPD: values and changes by hand", ipds={IPD_IP: simulator}) as network:
        amp = ObservedIpd(IPD_IP)
        controller = with_controller(amp)
        run_ipd(network, amp, 15)
        controller.set_value(IPD_ID, "gain/0", -7.3)
        run_ipd(network, amp, 15)
        gain = struct.unpack(">h", simulator.settings[IPD_GAIN])[0] / 100
        check("wanted value arrives", gain == -7.3, gain)
        simulator.settings[IPD_GAIN] = struct.pack(">h", -1250)
        run_ipd(network, amp, 30)
        check("a change by hand is not overwritten", amp.wanted["gain/0"] == -12.5, amp.wanted)


def test_ipd_standby():
    simulator = IpdSimulator(ipd_settings(), 0.1)
    simulator.settings[IPD_MUTES[1]] = b"\1"
    with scene("IPD: standby and back", ipds={IPD_IP: simulator}) as network:
        amp = ObservedIpd(IPD_IP)
        with_controller(amp)
        run_ipd(network, amp, 15)
        amp.command = STANDBY_COMMAND
        start = len(network.log)
        run_ipd(network, amp, 40)
        check("standby", simulator.is_standby and amp.is_standby, amp.describe())
        check("muted before", not any(ipd_outputs(simulator)))
        times = [entry[0] for entry in network.log[start:]]
        pauses = [later - earlier for earlier, later in zip(times, times[1:])]
        check("silent for 9 s before, so that it stores the mutes", max(pauses) > 9, max(pauses))
        amp.command = POWER_ON_COMMAND
        run_ipd(network, amp, 60)
        check("on, and open as before", ipd_outputs(simulator) == [True, False])


def test_restart_with_group_eq():
    """The program ends without taking its EQ back. The next start must know it."""
    cvr, ipd = CvrSimulator(cvr_settings(), 0), IpdSimulator(ipd_settings(), 0)
    with scene("restart with group EQ", {CVR_IP: cvr}, {IPD_IP: ipd}) as network:
        folder = tempfile.mkdtemp()

        def start():
            controller = Controller(folder)
            amps = [ObservedCvr(CVR_IP), ObservedIpd(IPD_IP)]
            for amp in amps:
                controller.add_amp(amp)
                observe(network, amp, 6)
            return controller, amps

        def settle(controller, amps):
            for amp in amps:
                observe(network, amp, 15)
            controller.write_files()

        controller, amps = start()
        settings = bytes(cvr.settings), dict(ipd.settings)
        controller.change_group_eq("Alle", {"band": 0, "hz": 200, "db": -5, "q": 1})
        settle(controller, amps)
        with_eq = bytes(cvr.settings), dict(ipd.settings)
        controller, amps = start()
        band = controller.groups["Alle"]["A"][0]
        check("the group shows its EQ", (band["hz"], band["db"]) == (200, -5), band)
        settle(controller, amps)
        check("nothing was sent", (bytes(cvr.settings), dict(ipd.settings)) == with_eq)
        controller.change_group_eq("Alle", {"band": 0, "db": 0})
        settle(controller, amps)
        levels = [amp.current[f"eqdb/{place}/0"] for amp in amps for place in (0, 1)]
        check("flat again, not twice", levels == [0, 0, 0, 0], levels)
        controller.change_group_eq("Alle", {"band": 0, "db": -5})
        settle(controller, amps)
        controller, amps = start()
        for amp in amps:
            amp.reset()
        settle(controller, amps)
        is_original = bytes(cvr.settings) == settings[0] and dict(ipd.settings) == settings[1]
        check("everything as before the first start", is_original)
        controller.change_group_eq("Alle", {"band": 0, "db": -5})
        settle(controller, amps)
        cvr.settings = bytearray(settings[0])
        controller, amps = start()
        is_offered = amps[0].needs_group_eq and not amps[1].needs_group_eq
        check("an amplifier with another state is not touched", bytes(cvr.settings) == settings[0])
        check("but the EQ is offered", is_offered, [amp.needs_group_eq for amp in amps])


class Restarts:
    """One CVR and a program that crashes and starts again."""

    def __init__(self, network, simulator):
        self._network = network
        self.folder = tempfile.mkdtemp()
        self._simulator = simulator
        self.start()

    def start(self):
        self.controller = Controller(self.folder)
        self.amp = ObservedCvr(CVR_IP)
        self.controller.add_amp(self.amp)
        self.observe()

    def observe(self):
        observe(self._network, self.amp, 6)

    def set_level(self, db):
        self.controller.change_group_eq("Alle", {"band": 0, "hz": 200, "db": db, "q": 1})

    def shown_level(self):
        return self.controller.groups["Alle"]["A"][0]["db"]

    def levels(self):
        """Levels of all bands at the first input that are not flat."""
        bands = cvr.read_raw_filters(bytes(self._simulator.settings), "in", 0)
        return [round(band.db, 1) for band in bands if band.is_on and band.db]


def test_crash_and_other_preset():
    simulator = CvrSimulator(cvr_settings(), 0)
    with scene("crash, then another preset", {CVR_IP: simulator}) as network:
        program = Restarts(network, simulator)
        settings = bytes(simulator.settings)
        original = program.levels()
        program.set_level(-3)
        program.observe()
        simulator.settings = bytearray(settings)
        program.start()
        check("nothing was sent", bytes(simulator.settings) == settings)
        check("the group shows its EQ", program.shown_level() == -3, program.shown_level())
        check("the EQ is offered", program.amp.needs_group_eq)
        program.controller.send_eq_again()
        program.observe()
        check("and arrives on request", program.levels() == [*original, -3], program.levels())


def test_offer_survives_restarts():
    simulator = CvrSimulator(cvr_settings(), 0)
    with scene("the offer survives restarts", {CVR_IP: simulator}) as network:
        program = Restarts(network, simulator)
        settings = bytes(simulator.settings)
        program.set_level(-3)
        program.observe()
        simulator.settings = bytearray(settings)
        for _ in range(3):
            program.start()
            program.controller.write_files()
        is_offered = program.amp.needs_group_eq and program.shown_level() == -3
        check("still offered after three restarts", is_offered, program.shown_level())
        program.amp.reset()
        program.controller.write_files()
        program.start()
        check("not after it was taken back", not program.amp.needs_group_eq)
        check("nothing was sent", bytes(simulator.settings) == settings)


def test_open_again_after_restart():
    simulator = CvrSimulator(cvr_settings(), 0)
    with scene("open again after a restart", {CVR_IP: simulator}) as network:
        program = Restarts(network, simulator)
        for channel, is_muted in enumerate((0, 0, 1, 0)):
            program.controller.set_value(CVR_ID, f"mute/{channel}", is_muted)
        program.observe()

        def restart_muted():
            program.controller.mute_all()
            program.observe()  # Without write_files(), which is only called every second
            program.start()

        def can_open_again():
            return program.controller.describe()["alles_stumm"]

        restart_muted()
        check("still muted, nothing opens by itself", not any(cvr_outputs(simulator)))
        check("opening is offered", can_open_again())
        program.controller.open_again()
        program.observe()
        is_same = cvr_outputs(simulator) == [True, True, False, True]
        check("opens only what was open", is_same, cvr_outputs(simulator))
        restart_muted()
        program.controller.set_value(CVR_ID, "mute/0", 1)
        program.controller.open_again()
        program.observe()
        is_same = cvr_outputs(simulator) == [False, True, False, True]
        check("muted by hand meanwhile stays muted", is_same, cvr_outputs(simulator))
        program.controller.mute_all()
        program.observe()
        program.controller.write_files()
        name = b"#07.Andere Boxen"
        simulator.settings[2160:2192] = name.ljust(32, b"\0")
        program.start()
        check("not offered with another preset", not can_open_again())
        program.controller.set_value(CVR_ID, "mute/0", 0)
        program.observe()
        restart_muted()
        path = f"{program.folder}/alles_stumm.json"
        check("remembered on the same day", MuteMemory(path).recall_opened())
        with mock.patch("time.time", return_value=network.now + 13 * 3600):
            check("forgotten the next day", not MuteMemory(path).recall_opened())
            program.controller.mute_all()
            check("a second press counts again", MuteMemory(path).recall_opened())
        with open(path, "w", encoding="utf-8") as file:
            json.dump({"zeit": network.now, "amps": {CVR_ID: 5}}, file)
        check("a wrong file does not stop the start", not MuteMemory(path).recall_opened())
        path = f"{program.folder}/gruppen_eq.json"
        with open(path, "w", encoding="utf-8") as file:
            json.dump({"gruppen": {"Alle": 5}, "amps": {CVR_ID: 5}}, file)
        check("neither with the EQ", EqMemory(path).recall_amp(CVR_ID) is None)


def test_crash_right_after_a_change():
    simulator = CvrSimulator(cvr_settings(), 0)
    with scene("crash right after a change", {CVR_IP: simulator}) as network:
        program = Restarts(network, simulator)
        original = program.levels()
        program.set_level(-3)
        program.observe()  # Without write_files(), which is only called every second
        program.start()
        is_known = program.shown_level() == -3 and not program.amp.needs_group_eq
        check("an EQ that has just arrived is known", is_known, program.shown_level())
        program.set_level(-6)  # Crash before it is sent
        program.start()
        check("the older EQ is still there", program.levels() == [*original, -3], program.levels())
        check("the new one is offered", program.shown_level() == -6 and program.amp.needs_group_eq)
        program.controller.send_eq_again()
        program.observe()
        check("and replaces the older one", program.levels() == [*original, -6], program.levels())
        program.set_level(0)  # Crash before it is sent
        program.start()
        program.controller.send_eq_again()
        program.observe()
        check("flat, nothing is left over", program.levels() == original, program.levels())


def test_low_shelves():
    before = [cvr.channel_values(cvr.neutral_channel()) for _ in range(cvr.CHANNELS)]
    for type_ in ("Low Shelf", "GenLow", "BWLowShelf", "BesLowShelf"):
        channel = cvr.neutral_channel()
        channel["eq"][0].update(an=True, typ=type_, hz=200, db=6, q=0.7)
        after = [cvr.channel_values(channel), *before[1:]]
        increase, frequency = largest_increase(before, after, 0)
        check(f"{type_}: louder at the bottom", increase > 5 and frequency < 100, frequency)


def test_saved_states():
    with tempfile.TemporaryDirectory() as folder:
        amp = ObservedCvr(CVR_IP)
        amp.preset = "Test"
        amp.current = {"gain/0": -3.0, "gain/1": None}
        states = SavedStates(folder)
        states.save("Eins", {}, {CVR_ID: amp})
        first = states.names()
        states.save("Zwei", {}, {CVR_ID: amp})
        is_shown = first == ["Eins"] and states.names() == ["Eins", "Zwei"]
        check("saved states appear at once", is_shown, states.names())
        amp.current = {"gain/0": -3.0, "gain/1": -5.0}
        lines, _, _ = states.compare("Eins", {CVR_ID: amp})
        check("a value unknown when saving is left out", lines == [], lines)


def test_borrowed_amp():
    simulator = CvrSimulator(cvr_settings(), 0)
    with scene("job of the setup during the observation", {CVR_IP: simulator}) as network:
        amp = ObservedCvr(CVR_IP)
        controller = with_controller(amp)
        run_cvrs(network, [amp], 3)
        controller.set_value(CVR_ID, "mute/0", 0)
        run_cvrs(network, [amp], 3)
        amp.last_seen = 0  # There is no second thread here that could release it
        with amp.borrow(CHANGES_PRESET):
            twice = False
            try:
                with amp.borrow(CHANGES_PRESET):
                    pass
            except RuntimeError:
                twice = True
            check("only one job at a time", twice)
            CvrDevice(CVR_IP).switch_power(turn_on=False)
            CvrDevice(CVR_IP).switch_power(turn_on=True)
        amp.last_seen = network.now
        too_early = raises(lambda: controller.set_value(CVR_ID, "mute/0", 0), "noch gelesen")
        check("opening right after a job is refused and explained", too_early)
        run_cvrs(network, [amp], 10)
        check("old wishes never open an output", not any(cvr_outputs(simulator)))


# ---------- "All muted" during a job ----------


class OneAmp:
    """What the actions of the setup need of server/rig.py."""

    def __init__(self, amp):
        self._amp = amp
        self.controller = with_controller(amp)
        # The simulation has no second thread that could release the amplifier
        amp.released = mock.Mock(wait=lambda _: True)

    def find(self, _type, _ip):
        return self._amp

    def set_name(self, amp, name):
        amp.name = name

    def remember_sent_preset(self, amp, name):
        """Only for the display."""

    def forget_sent_preset(self, amp):
        """Only for the display."""

    def sent_preset_name(self, _amp):
        return ""


def observe(network, amp, seconds):
    if amp.amp_type == "IPD":
        run_ipd(network, amp, seconds)
    else:
        run_cvrs(network, [amp], seconds)


def create_open_amp(amp_type):
    """(simulator, observed amplifier, arguments for scene(), function: which outputs are open)"""
    if amp_type == "CVR":
        simulator = CvrSimulator(cvr_settings(), 0)
        for channel in range(4):
            simulator.settings[CVR_OPEN + CVR_BLOCK_SIZE * channel] = 1
        scene_arguments = {"cvrs": {CVR_IP: simulator}}
        return simulator, ObservedCvr(CVR_IP), scene_arguments, lambda: cvr_outputs(simulator)
    simulator = IpdSimulator(ipd_settings(), 0)
    for address in IPD_MUTES:
        simulator.settings[address] = b"\0"
    scene_arguments = {"ipds": {IPD_IP: simulator}}
    return simulator, ObservedIpd(IPD_IP), scene_arguments, lambda: ipd_outputs(simulator)


def run_action(rig, amp, action, **parameters):
    """Returns the German fault text or ''."""
    try:
        amp_actions.run(rig, (amp.amp_type, amp.ip), action, lambda *_: None, **parameters)
    except UserError as error:
        return str(error)
    return ""


def list_actions(preset):
    return (
        ("send, mutes as before", "send", {"preset": preset, "mute": "vorher"}),
        ("send, mutes of the preset", "send", {"preset": preset, "mute": "preset"}),
        ("load", "load", {"slot": 9, "mute": "vorher"}),
        ("save", "save", {"preset": preset, "slot": 9, "name": "Nine", "replaced_name": "Nine"}),
    )


def open_all(network, amp, preset):
    device = CvrDevice(CVR_IP) if amp.amp_type == "CVR" else IpdDevice(IPD_IP)
    device.save_slot(preset, 9, "Nine", replaced_name="Nine")
    device.send_preset(preset, mute="preset")
    device.close()
    with amp.borrow(CHANGES_PRESET):
        """Forget all old wishes."""
    observe(network, amp, 6)


def test_mute_all_during_job(amp_type):
    _, amp, scene_arguments, outputs = create_open_amp(amp_type)
    with scene(f"{amp_type}: all muted during a job", **scene_arguments) as network:
        rig = OneAmp(amp)
        observe(network, amp, 6)
        device = CvrDevice(CVR_IP) if amp_type == "CVR" else IpdDevice(IPD_IP)
        preset = device.read_preset()
        preset["kanaele"][0]["delay"] = 1.0  # An empty preset would need a confirmation
        device.close()
        for title, action, parameters in list_actions(preset):
            for delay in (0.05, 0.4, 2, 6):
                open_all(network, amp, preset)
                was_open = all(outputs())
                network.at(network.now - 1_000_000 + delay, rig.controller.mute_all)
                run_action(rig, amp, action, **parameters)
                observe(network, amp, 10)
                is_muted = was_open and not any(outputs())
                check(f"{title}: stays muted after {delay} s", is_muted, (was_open, outputs()))


def test_mute_all_while_switching_on(amp_type):
    simulator, amp, scene_arguments, outputs = create_open_amp(amp_type)
    with scene(f"{amp_type}: all muted while switching on", **scene_arguments) as network:
        rig = OneAmp(amp)
        observe(network, amp, 6)
        run_action(rig, amp, "power", turn_on=False)
        observe(network, amp, 6)
        run_action(rig, amp, "power", turn_on=True)
        observe(network, amp, 6)
        check("normally open as before", all(outputs()), outputs())
        run_action(rig, amp, "power", turn_on=False)
        observe(network, amp, 6)
        network.at(network.now - 1_000_000 + 1, rig.controller.mute_all)
        run_action(rig, amp, "power", turn_on=True)
        observe(network, amp, 40)
        check("stays muted", not simulator.is_standby and not any(outputs()), outputs())


def test_mute_all_before_standby():
    for is_cancelled in (False, True):
        simulator, amp, scene_arguments, outputs = create_open_amp("IPD")
        with scene("IPD: all muted while standby is prepared", **scene_arguments) as network:
            controller = with_controller(amp)
            run_ipd(network, amp, 6)
            amp.command = STANDBY_COMMAND
            network.at(network.now - 1_000_000 + 5, controller.mute_all)
            if is_cancelled:
                cancel = lambda amp=amp: setattr(amp, "command", POWER_ON_COMMAND)  # noqa: E731
                network.at(network.now - 1_000_000 + 8, cancel)
            run_ipd(network, amp, 40)
            check("standby or cancelled", simulator.is_standby != is_cancelled)
            amp.command = POWER_ON_COMMAND
            run_ipd(network, amp, 60)
            check("stays muted", not simulator.is_standby and not any(outputs()), outputs())


def test_muted_after_failed_save():
    """The slot stores the mutes, so the outputs are open for a moment. Never after a fault."""
    for amp_type, device_type in (("CVR", CvrDevice), ("IPD", IpdDevice)):
        _, amp, scene_arguments, outputs = create_open_amp(amp_type)
        with scene(f"{amp_type}: saving fails", **scene_arguments):
            device = device_type(amp.ip)
            preset = device.read_preset()
            names = device.read_slot_names()
            answers = [names, UserError("no names")]
            with mock.patch.object(device, "read_slot_names", side_effect=answers):
                has_failed = raises(lambda d=device, p=preset: d.save_slot(p, 9, "X"), "no names")
            check("muted", has_failed and not any(outputs()), outputs())
            device.close()


def test_cvr_faults():
    """Faults of single channels get into the readings, the log and the recording."""
    simulator = CvrSimulator(cvr_settings(), loss=0)
    simulator.states = [0, 0, 0, 3]  # 3 is uncertain and no alarm
    in_scene = scene("faults of a CVR", {CVR_IP: simulator})
    with in_scene as network, tempfile.TemporaryDirectory() as folder:
        controller = Controller(folder)
        amp = ObservedCvr(CVR_IP)
        controller.add_amp(amp)
        run_cvrs(network, [amp], 2)
        watchers, rows = {}, []
        for states in ([0, 0, 0, 3], [0, 6, 4, 3], [0, 0, 4, 3]):
            simulator.states = states
            run_cvrs(network, [amp], 1)
            rows.append(recorder._record_amp(amp, controller, watchers))
        check("state 3 is no fault", amp.readings["stoerung"][3] == "", amp.readings["stoerung"])
        check("and is not called open", amp.readings["zustand"][3] == "Zustand 3")
        texts = [text for _, text in controller.journal.recent()][-3:]
        expected = ["Kanal 2: DC-Schutz", "Kanal 3: Überlast", "Kanal 2: DC-Schutz vorbei"]
        has_all = all(text.endswith(end) for text, end in zip(texts, expected))
        check("faults in the log", has_all and len(texts) == 3, texts)
        columns = [row.rstrip("\n").split(";")[-1] for row in rows]
        recorded = ["", "Kanal 2 DC-Schutz, Kanal 3 Überlast", "Kanal 3 Überlast"]
        check("faults in the recording", columns == recorded, columns)


def main():
    with tempfile.TemporaryDirectory() as folder:
        AutomaticBackups.folder = folder
        for test in (
            test_forbidden_packets,
            test_cvr_jobs,
            test_ipd_jobs,
            test_whole_amp,
            test_locked_ipd,
            test_missing_amps,
            test_cvr_values,
            test_cvr_faults,
            test_other_preset,
            test_group_level_at_the_limits,
            test_missing_cvr_keeps_its_name,
            test_ipd_values,
            test_ipd_standby,
            test_restart_with_group_eq,
            test_crash_and_other_preset,
            test_crash_right_after_a_change,
            test_offer_survives_restarts,
            test_open_again_after_restart,
            test_low_shelves,
            test_saved_states,
            test_borrowed_amp,
            test_mute_all_before_standby,
            test_muted_after_failed_save,
        ):
            test()
        for amp_type in ("CVR", "IPD"):
            test_mute_all_during_job(amp_type)
            test_mute_all_while_switching_on(amp_type)
    finish()


if __name__ == "__main__":
    main()
