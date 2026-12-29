# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The amplifier protocol against simulators with a virtual clock: hours pass within seconds.

Packets get lost and are refused, somebody changes values by hand, amplifiers disappear. Every
packet is checked: only what is needed may ever be sent to an amplifier.
"""

import contextlib
import copy
import struct
import tempfile
from unittest import mock

from checks import check, finish
from sample_presets import cvr_settings, ipd_settings
from simulators import CvrSimulator, IpdSimulator
from virtual_network import VirtualNetwork

from ampcontrol.control.controller import Controller
from ampcontrol.errors import UserError
from ampcontrol.protocol.backups import AutomaticBackups
from ampcontrol.protocol.cvr.connection import CvrConnection
from ampcontrol.protocol.cvr.device import CvrDevice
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


def check_jobs(device_type, ip, simulator, output_is_open):
    """output_is_open() -> for each output whether it is open in the simulator."""
    device = device_type(ip)
    preset = edited(device.read_preset())
    for channel in preset["kanaele"]:
        channel["offen"] = True
    result = device.send_preset(preset, mute="stumm")
    check("sent and read back", result["geschrieben"] > 0, result)
    check("muted afterwards", not any(output_is_open()), output_is_open())
    device.save_slot(preset, 9, "Nine")
    check("saved", device.read_slot_names()[8] == "Nine")
    check("muted after saving", not any(output_is_open()), output_is_open())
    occupied = raises(lambda: device.save_slot(preset, 9, "Ten"), "belegt")
    check("an occupied slot is not overwritten", occupied)
    device.save_slot(preset, 9, "Ten", replaced_name="Nine")
    check("but if the user agreed", device.read_slot_names()[8] == "Ten")
    loaded = device.load_slot(9, mute="stumm")
    check("loaded like saved", comparable(loaded) == comparable(preset))
    check("muted after loading", not any(output_is_open()), output_is_open())
    device.send_preset(preset, mute="preset")
    check("open as in the preset", all(output_is_open()), output_is_open())
    check("standby", device.switch_power(turn_on=False) == {"an": False} and simulator.is_standby)
    check("on again", device.switch_power(turn_on=True) == {"an": True})
    check("and muted", not any(output_is_open()), output_is_open())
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
        run_cvrs(network, [amp], 10)
        check("old wishes never open an output", not any(cvr_outputs(simulator)))


def main():
    with tempfile.TemporaryDirectory() as folder:
        AutomaticBackups.folder = folder
        for test in (
            test_forbidden_packets,
            test_cvr_jobs,
            test_ipd_jobs,
            test_locked_ipd,
            test_missing_amps,
            test_cvr_values,
            test_other_preset,
            test_missing_cvr_keeps_its_name,
            test_ipd_values,
            test_ipd_standby,
            test_borrowed_amp,
        ):
            test()
    finish()


if __name__ == "__main__":
    main()
