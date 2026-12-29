# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Standby and back: the outputs come back as they were, and "all muted" always wins."""

import time

from checks import check, finish
from program import (
    CVR,
    IPD,
    amp,
    post,
    run_job,
    running_program,
    value,
    values,
    wait_until,
)


def is_in_standby(amp_id):
    return amp(amp_id)["standby"]


def switch(amp_id, *, turn_on):
    answer = run_job("/amp/strom", amp_id, an=turn_on)
    wait_until(lambda: bool(is_in_standby(amp_id)) != turn_on, 40)
    return answer


def test_mutes_come_back(amp_id):
    mutes = [channel % 2 for channel in range(amp(amp_id)["kanaele"])]
    for channel, is_muted in enumerate(mutes):
        post("/setzen", amp=amp_id, p=f"mute/{channel}", wert=is_muted)
    check(
        f"{amp_id}: every second output muted", wait_until(lambda: values(amp_id, "mute") == mutes)
    )
    switch(amp_id, turn_on=False)
    opened = [channel + 1 for channel, is_muted in enumerate(mutes) if not is_muted]
    shows_opened = wait_until(lambda: amp(amp_id)["oeffnet"] == opened)
    check(f"{amp_id}: standby shows what will open", shows_opened, amp(amp_id)["oeffnet"])
    answer = switch(amp_id, turn_on=True)
    came_back = wait_until(lambda: values(amp_id, "mute") == mutes, 40)
    check(f"{amp_id}: on, outputs as before", came_back, (values(amp_id, "mute"), answer))


def test_all_muted_wins(amp_id):
    switch(amp_id, turn_on=False)
    post("/alles/stumm", an=True)
    switch(amp_id, turn_on=True)
    time.sleep(3)
    all_muted = [1] * amp(amp_id)["kanaele"]
    stays_muted = wait_until(lambda: values(amp_id, "mute") == all_muted, 40)
    check(f"{amp_id}: muted during standby stays muted", stays_muted, values(amp_id, "mute"))


def test_power_on_in_overview():
    """The overview switches the IPD without a job of the setup."""
    post("/setzen", amp=IPD, p="mute/0", wert=0)
    wait_until(lambda: value(IPD, "mute/0") == 0)
    switch(IPD, turn_on=False)
    post("/power", amp=IPD, an=True)
    is_back = wait_until(lambda: not is_in_standby(IPD) and values(IPD, "mute") == [0, 1], 60)
    check("IPD switched on in the overview", is_back, values(IPD, "mute"))


def main():
    with running_program():
        for amp_id in (CVR, IPD):
            test_mutes_come_back(amp_id)
            test_all_muted_wins(amp_id)
        test_power_on_in_overview()
    finish()


if __name__ == "__main__":
    main()
