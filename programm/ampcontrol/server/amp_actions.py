# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Actions of the setup page at one amplifier: read, send, load, save, standby ...

Meanwhile the observation of this amplifier pauses, all others go on.
"""

import ipaddress
from typing import Callable, NamedTuple, Union

from ..errors import UserError
from ..protocol.backups import back_up_amp, restore_amp
from ..protocol.cvr.device import CvrDevice
from ..protocol.ipd.device import IpdDevice
from ..protocol.observed_amp import (
    CHANGES_MUTES,
    CHANGES_NOTHING,
    CHANGES_PRESET,
    open_channels,
)

_DEVICES = {"CVR": CvrDevice, "IPD": IpdDevice}


def _load_slot(device, slot, mute):
    preset = device.load_slot(slot, mute=mute)
    return {"preset": preset, "offen": device.find_open_outputs()}


class _Action(NamedTuple):
    work: Union[str, Callable]  # Name of a method, or a function that gets the device
    effect: str  # What it leaves behind in the amplifier
    describe: Callable = None  # (parameters, result) -> German text for the log


def _describe_power(parameters, result):
    if not parameters["turn_on"]:
        return "Standby"
    opened = ", ".join(map(str, result.get("auf") or []))
    return "eingeschaltet, " + (f"offen: {opened}" if opened else "alles stumm")


def _describe_outputs(result):
    """Read back from the amplifier: a locked IPD preset does not let us mute."""
    opened = result["offen"]
    if opened is None:
        return "Ausgänge können offen sein"
    return "noch offen: " + ", ".join(map(str, opened)) if opened else "danach stumm"


_ACTIONS = {
    "read": _Action("read_preset", CHANGES_NOTHING),
    "read_names": _Action("read_slot_names", CHANGES_NOTHING),
    "device": _Action("change_device", CHANGES_NOTHING),
    "power": _Action("switch_power", CHANGES_MUTES, _describe_power),
    "back_up": _Action(
        back_up_amp, CHANGES_MUTES, lambda p, r: f"ganz gesichert, {_describe_outputs(r)}"
    ),
    "restore": _Action(
        restore_amp,
        CHANGES_MUTES,
        lambda p, r: f"Sicherung zurückgespielt, {_describe_outputs(r)}",
    ),
    "load": _Action(
        _load_slot,
        CHANGES_PRESET,
        lambda p, r: f"Platz {p['slot']} geladen, {_describe_outputs(r)}",
    ),
    "send": _Action("send_preset", CHANGES_PRESET, lambda p, r: "Preset übertragen"),
    "save": _Action("save_slot", CHANGES_PRESET, lambda p, r: f"Platz {p['slot']} gespeichert"),
}


def _is_device_address(ip):
    """Broadcasts would control every amplifier in the network at once."""
    try:
        address = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    is_broadcast = ip.endswith((".0", ".255"))
    return not (is_broadcast or address.is_multicast or address.is_reserved)


_MUTE_AFTERWARDS = ("back_up", "restore")


def parse_address(request):
    amp_type, ip = request.get("amp"), str(request.get("ip") or "").strip()
    if amp_type not in _DEVICES or not ip:
        raise UserError("Bitte eine Endstufe wählen")
    if not _is_device_address(ip):
        raise UserError("Das ist keine gültige IP-Adresse. Beispiel: 192.168.1.20")
    return amp_type, ip


def _remember_mutes(amp):
    """Before standby: the mutes that shall come back afterwards."""
    with amp.lock:
        amp.mutes_before_job = {
            name: amp.wanted.get(name, value)
            for name, value in amp.current.items()
            if name.startswith("mute") and value is not None
        }


def _switch_on(amp, borrowed, work):
    """The outputs come back as before standby. The observation sends and checks the mutes."""
    mutes = dict(amp.mutes_to_restore())
    # If it fails, it may be on nevertheless: stay muted, and keep the mutes for the next try
    amp.mutes_before_job = dict(mutes)
    borrowed.was_switched_on = True
    borrowed.mutes_afterwards = dict.fromkeys(amp.mute_names(), 1)
    result = work()
    borrowed.mutes_afterwards = mutes
    amp.mutes_before_job = None
    result["auf"] = open_channels(borrowed.allowed_mutes())
    return result


def _update_names(rig, amp, action, parameters, result):
    if action == "device" and parameters.get("name") is not None:
        rig.set_name(amp, result["name"])
    if action == "send":
        rig.remember_sent_preset(amp, str(parameters["preset"].get("name") or ""))
    elif _ACTIONS[action].effect == CHANGES_PRESET:
        rig.forget_sent_preset(amp)
    if action == "read" and rig.sent_preset_name(amp):
        result["name"] = rig.sent_preset_name(amp)


def _work_at(address, work, report, parameters, amp=None, borrowed=None):
    amp_type, ip = address
    device = _DEVICES[amp_type](ip, report)
    if borrowed:
        device.muted_channels = borrowed.muted_channels
    try:
        if callable(work):
            return work(device, **parameters)
        return getattr(device, work)(**parameters)
    except OSError as error:
        raise UserError(f"{amp_type} {ip}: {error}") from error
    finally:
        if borrowed and device.may_be_open:  # The observation goes on trying to mute
            borrowed.mutes_afterwards = dict.fromkeys(amp.mute_names(), 1)
        device.close()


def run(rig, address, action, report, **parameters):
    """Run an action and return its result. `report` takes text and progress."""
    work, effect, describe = _ACTIONS[action]
    turns_on = parameters.get("turn_on") if action == "power" else None
    if action == "power" and turns_on is None:
        effect = CHANGES_NOTHING
    amp = rig.find(*address)
    if not amp:
        return _work_at(address, work, report, parameters)
    if turns_on is False and not amp.is_standby:
        _remember_mutes(amp)
    elif action in _MUTE_AFTERWARDS:
        amp.mutes_before_job = None  # Muted afterwards, also when it is switched on later
    try:
        with amp.borrow(effect) as borrowed:

            def do_work():
                return _work_at(address, work, report, parameters, amp, borrowed)

            result = _switch_on(amp, borrowed, do_work) if turns_on else do_work()
            _update_names(rig, amp, action, parameters, result)
    except RuntimeError as error:
        raise UserError(str(error)) from error
    if effect != CHANGES_NOTHING:
        rig.controller.log(f"{amp.display_name()}: {describe(parameters, result)}")
    return result
