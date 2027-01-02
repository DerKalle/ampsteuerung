# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Changes which channels belong to which group."""

import copy
import json
import re

from ..errors import UserError
from .groups import amp_id, new_group
from .stored_values import is_channel

_MAX_GROUPS = 12
_VALID_NAME = re.compile(r"[^<>&\"]{1,24}")


def load_channel_list(path):
    """Empty if there is no such file, or a damaged one."""
    try:
        with open(path, encoding="utf-8") as file:
            return [channel for channel in json.load(file) if is_channel(channel)]
    except (OSError, ValueError, TypeError):
        return []


def check_selection(selection):
    """selection: {group name: [channel ids]}"""
    if not isinstance(selection, dict) or not 1 <= len(selection) <= _MAX_GROUPS:
        raise UserError("1 bis 12 Gruppen")
    seen = set()
    for name, channels in selection.items():
        if not _VALID_NAME.fullmatch(name) or not isinstance(channels, list):
            raise UserError("Gruppenname ungültig")
        for channel in channels:
            if not is_channel(channel):
                raise UserError("Kanal ungültig")
            if channel in seen:
                raise UserError(f"{channel} steckt in zwei Gruppen")
            seen.add(channel)


def _create_group(channels, old_groups):
    """If all channels come from one group, its level and EQ go on, so nothing changes."""
    sources = [
        next((group for group in old_groups.values() if channel in group["kanaele"]), None)
        for channel in channels
    ]
    source = sources[0] if sources else None
    if source and all(other is source for other in sources):
        return {**copy.deepcopy(source), "kanaele": []}
    return new_group()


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
        is_known = name in old_groups
        group = copy.deepcopy(old_groups[name]) if is_known else _create_group(channels, old_groups)
        # Channels of amplifiers that are not connected right now stay in their group
        absent = [c for c in group["kanaele"] if c not in present and c not in channels]
        group["kanaele"] = [c for c in channels if c in present] + absent
        group["basis"] = {c: level for c, level in group["basis"].items() if c in channels}
        groups[name] = group
    return groups


def values_before_eq(rig, channel):
    """Values that take back the EQ of a group."""
    amp, _ = rig.channel(channel)
    places = {place for _, place in rig.eq_places(channel)}
    return {
        (amp_id(amp), name): value
        for name, value in amp.initial.items()
        if name.startswith("eq") and int(name.split("/")[1]) in places
    }


def keep_new_channels(rig, old_groups, groups, known_ids):
    """For a saved state: channels of amplifiers that it does not know stay in their group.

    Returns {(amp id, value name): value}, which takes back the EQ of those without a group."""
    members = {channel for group in groups.values() for channel in group["kanaele"]}
    values = {}
    for name, old_group in old_groups.items():
        for channel in old_group["kanaele"]:
            is_new = channel.rsplit("/", 1)[0] not in known_ids
            if channel in members:
                continue
            if is_new and name in groups:
                groups[name]["kanaele"].append(channel)
            elif rig.channel(channel)[0]:
                values.update(values_before_eq(rig, channel))
    return values


def regroup(rig, old_groups, selection):
    """Return (new groups, {(amp id, value name): value}).

    Every channel keeps its level. A channel without base level gets one that fits to its new group
    when the group is moved, see Controller._group_levels(). The EQ is the one of the new group.
    """
    groups = _new_groups(rig, old_groups, selection)
    old_name_of = {c: name for name, group in old_groups.items() for c in group["kanaele"]}
    new_name_of = {c: name for name, channels in selection.items() for c in channels}
    all_values = {}
    for channel in rig.all_channels():
        if old_name_of.get(channel) == new_name_of.get(channel):
            continue
        if channel in old_name_of:
            all_values.update(values_before_eq(rig, channel))
    rig.align_shared_eq(groups)
    for group in groups.values():
        if group["eq_benutzt"]:
            all_values.update(rig.eq_values(group))
    rig.note_sent_eq(all_values)
    return groups, all_values
