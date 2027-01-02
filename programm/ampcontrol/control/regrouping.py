# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Changes which channels belong to which group."""

import copy
import re

from ..errors import UserError
from .groups import amp_id, new_group

_MAX_GROUPS = 12
_VALID_NAME = re.compile(r"[^<>&\"]{1,24}")


def check_selection(selection):
    """selection: {group name: [channel ids]}"""
    if not isinstance(selection, dict) or not 1 <= len(selection) <= _MAX_GROUPS:
        raise UserError("1 bis 12 Gruppen")
    seen = set()
    for name, channels in selection.items():
        if not _VALID_NAME.fullmatch(name) or not isinstance(channels, list):
            raise UserError("Gruppenname ungültig")
        for channel in channels:
            if channel in seen:
                raise UserError(f"{channel} steckt in zwei Gruppen")
            seen.add(channel)


def rename(groups, old_name, new_name):
    """Returns the groups in the same order. Nothing changes in the amplifiers."""
    if not _VALID_NAME.fullmatch(new_name):
        raise UserError("Gruppenname ungültig")
    if old_name not in groups:
        raise UserError("Diese Gruppe gibt es nicht mehr")
    if new_name in groups:
        raise UserError("Diese Gruppe gibt es schon")
    return {new_name if name == old_name else name: group for name, group in groups.items()}


def _new_groups(rig, old_groups, selection):
    present = set(rig.all_channels())
    groups = {}
    for name, channels in selection.items():
        group = copy.deepcopy(old_groups[name]) if name in old_groups else new_group()
        # Channels of amplifiers that are not connected right now stay in their group
        absent = [c for c in group["kanaele"] if c not in present and c not in channels]
        group["kanaele"] = [c for c in channels if c in present] + absent
        group["basis"] = {c: level for c, level in group["basis"].items() if c in channels}
        groups[name] = group
    return groups


def _group_of_channel(groups):
    return {channel: group for group in groups.values() for channel in group["kanaele"]}


def _leave_group(rig, channel, group):
    """Values that take back EQ and level of the group."""
    amp, index = rig.channel(channel)
    places = {place for _, place in rig.eq_places(channel)}
    values = {
        name: value
        for name, value in amp.initial.items()
        if name.startswith("eq") and int(name.split("/")[1]) in places
    }
    if channel in group["basis"]:
        values[f"gain/{index}"] = group["basis"][channel]
    return values


def _join_group(rig, channel, group, values):
    """Shift the channel by the level of its new group."""
    if not (group["gain"] or group.get("balance")):
        return {}
    amp, index = rig.channel(channel)
    name = f"gain/{index}"
    base = values.get(name, amp.wanted.get(name, amp.current.get(name)))
    if base is None:
        return {}
    group["basis"][channel] = base
    return {name: base + rig.level_offset(group, channel)}


def regroup(rig, old_groups, selection):
    """Return (new groups, {(amp id, value name): value}).

    Channels that leave a group lose its EQ and level.
    """
    groups = _new_groups(rig, old_groups, selection)
    old_group_of = _group_of_channel(old_groups)
    new_group_of = _group_of_channel(groups)
    old_name_of = {c: name for name, group in old_groups.items() for c in group["kanaele"]}
    new_name_of = {c: name for name, channels in selection.items() for c in channels}
    all_values = {}
    for channel in rig.all_channels():
        if old_name_of.get(channel) == new_name_of.get(channel):
            continue
        values = {}
        if channel in old_group_of:
            values = _leave_group(rig, channel, old_group_of[channel])
        if channel in new_group_of:
            values.update(_join_group(rig, channel, new_group_of[channel], values))
        amp, _ = rig.channel(channel)
        all_values.update({(amp_id(amp), name): value for name, value in values.items()})
    rig.align_shared_eq(groups)
    for group in groups.values():
        if group["eq_benutzt"]:
            all_values.update(rig.eq_values(group))
    return groups, all_values
