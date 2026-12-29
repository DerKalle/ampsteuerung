# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""What is in the simulated amplifiers at the beginning."""

import checks  # noqa: F401  makes ampcontrol importable

from ampcontrol.formats import cvr, ipd
from ampcontrol.formats.common import read_template


def cvr_settings():
    """Two tops, each from its own input, and two subs from the sum. Input EQs are bypassed."""
    preset = cvr.read_preset(read_template("empty.sd"), "Test Top Sub")
    crossover = {"an": True, "typ": "LR24", "hz": 80.0}
    for index, channel in enumerate(preset["kanaele"]):
        is_sub = index % 2 == 1
        side = "LR"[index // 2]
        channel["name"] = f"B18 Test {side}" if is_sub else f"Top Test {side}"
        channel["lp" if is_sub else "hp"] = dict(crossover)
        channel["ein"]["aus"] = True
        for source, mixer in enumerate(channel["mix"]):
            mixer.update(an=source < 2 and (is_sub or source == index // 2), db=0.0)
    return cvr.write_preset(preset)[: cvr.SYNC_SIZE]


def ipd_settings():
    """{address: bytes}"""
    return ipd.encode_preset(ipd.read_file(read_template("empty.icpreset")))
