# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Actions of the setup page at one amplifier: read, send, load, save, standby ...

Meanwhile the observation of this amplifier pauses, all others go on.
"""

import re
from typing import Callable, NamedTuple, Union

import geraete

from ..errors import UserError

# What an action leaves behind in the amplifier, as amp.leihen() expects it
_READS = "lesen"
_CHANGES_MUTES = "mute"
_CHANGES_PRESET = "preset"


class _Action(NamedTuple):
    work: Union[str, Callable]  # Name of a method, or a function that gets the connection
    effect: str
    describe: Callable = None  # (parameters, result) -> German text for the log


def _describe_power(parameters, result):
    if not parameters["an"]:
        return "Standby"
    opened = ", ".join(map(str, result.get("auf") or []))
    return "eingeschaltet, " + (f"offen: {opened}" if opened else "alles stumm")


_ACTIONS = {
    "read": _Action("dokument", _READS),
    "read_names": _Action("namen", _READS),
    "device": _Action("geraet", _READS),
    "power": _Action("strom", _CHANGES_MUTES, _describe_power),
    "back_up": _Action(
        geraete.amp_sichern, _CHANGES_MUTES, lambda p, r: "ganz gesichert, danach stumm"
    ),
    "restore": _Action(
        geraete.amp_zurueck, _CHANGES_MUTES, lambda p, r: "Sicherung zurückgespielt"
    ),
    "load": _Action("laden", _CHANGES_PRESET, lambda p, r: f"Platz {p['platz']} geladen"),
    "send": _Action("uebertragen", _CHANGES_PRESET, lambda p, r: "Preset übertragen"),
    "save": _Action("speichern", _CHANGES_PRESET, lambda p, r: f"Platz {p['platz']} gespeichert"),
}


def parse_address(request):
    amp_type, ip = request.get("amp"), str(request.get("ip", ""))
    if amp_type not in geraete.KLASSE or not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
        raise UserError("Bitte einen Amp wählen")
    return amp_type, ip


def _remember_mutes(amp):
    """Before standby: the mutes that shall come back afterwards."""
    amp.vor_mute = {
        name: amp.soll.get(name, value)
        for name, value in amp.ist.items()
        if name.startswith("mute") and value is not None
    }


def _open_as_before(amp, mutes):
    """After power-on. The observation sends these values and reads them back."""
    opened = [name for name, is_muted in mutes.items() if not is_muted]
    with amp.schloss:
        for name in opened:
            amp.soll[name] = 0
            amp.versuche[name] = 0
        amp.vor_mute = None
    return sorted(int(name.split("/")[1]) + 1 for name in opened)


def _update_names(rig, amp, action, parameters, result):
    if action == "device" and parameters.get("name") is not None:
        rig.set_name(amp, result["name"])
    if action == "send":
        rig.remember_sent_preset(amp, str(parameters["d"].get("name") or ""))
    elif _ACTIONS[action].effect == _CHANGES_PRESET:
        rig.forget_sent_preset(amp)
    if action == "read" and rig.sent_preset_name(amp):
        result["name"] = rig.sent_preset_name(amp)


def run(rig, address, action, report, **parameters):
    """Run an action and return its result. `report` takes text and progress."""
    work, effect, describe = _ACTIONS[action]
    turns_on = parameters.get("an") if action == "power" else None
    if action == "power" and turns_on is None:
        effect = _READS
    amp = rig.find(*address)
    if not amp:
        return geraete.ausfuehren(*address, work, report, **parameters)
    mutes = dict(amp.vor_standby or amp.mute_danach()) if turns_on else None
    if turns_on is False and not amp.standby:
        _remember_mutes(amp)
    try:
        with amp.leihen(effect):
            result = geraete.ausfuehren(*address, work, report, **parameters)
            _update_names(rig, amp, action, parameters, result)
    except RuntimeError as error:
        raise UserError(str(error)) from error
    if mutes is not None:
        result["auf"] = _open_as_before(amp, mutes)
    if effect != _READS:
        rig.controller.log(f"{amp.anzeige()}: {describe(parameters, result)}")
    return result
