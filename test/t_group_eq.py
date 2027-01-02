# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The EQ of a group works in the inputs of the CVR, before the matrix.

So it also changes all other outputs that are fed by the same input.
"""

from browser import open_browser
from checks import check, finish
from program import (
    CVR,
    CVR_2,
    IPD,
    URL,
    amp,
    groups,
    is_settled,
    post,
    run_job,
    running_program,
    send,
    undo,
    value,
    wait_until,
)

GROUPS = {
    "Tops": [f"{CVR}/0", f"{CVR}/2"],
    "Subs": [f"{CVR}/1", f"{CVR}/3"],
    "Rest": [f"{CVR_2}/{channel}" for channel in range(4)] + [f"{IPD}/0", f"{IPD}/1"],
}
MATRIX = [[0], [0], [1], [1]]
"""Inputs that feed each output: input 1 for the left side, input 2 for the right side."""


def first_band(amp_id=CVR):
    """Level of the first band of the group in every input."""
    return [value(amp_id, f"eqdb/{place}/0") for place in range(amp(amp_id)["kanaele"])]


def group_level(name):
    return groups()[name]["A"][0]["db"]


def read_matrix():
    routing = amp(CVR)["mess"].get("weg") or []
    return [[source[0] for source in output["q"]] for output in routing]


def set_matrix():
    preset = run_job("/amp/lesen", CVR)["ergebnis"]["preset"]
    for channel, sources in zip(preset["kanaele"], MATRIX):
        for source, mixer in enumerate(channel["mix"]):
            mixer.update(an=source in sources, db=0)
    job = run_job("/amp/senden", CVR, preset=preset, mute="vorher")
    is_set = wait_until(lambda: read_matrix() == MATRIX and is_settled(), 20)
    check("matrix", is_set, job)


def test_shared_inputs(before):
    send("/gruppe/eq", gruppe="Tops", band=0, hz=1000, db=-6, q=1)
    check("in the inputs of the group", first_band()[:2] == [-6, -6], first_band())
    check("others stay", first_band()[2:] == before[2:], (before, first_band()))
    check("the subs show the same EQ", group_level("Subs") == -6 and groups()["Subs"]["eq_benutzt"])
    check("but not the rest", group_level("Rest") == 0)
    send("/gruppe/eq", gruppe="Subs", band=0, db=-3)
    is_shared = first_band()[:2] == [-3, -3] and group_level("Tops") == -3
    check("the same from the other side", is_shared, first_band())
    undo()
    is_undone = first_band()[:2] == [-6, -6] and group_level("Tops") == group_level("Subs") == -6
    check("undo in both groups", is_undone, first_band())
    send("/gruppe/eq", gruppe="Rest", band=0, hz=500, db=-4, q=1)
    check("the IPD has an EQ for each channel", first_band(IPD) == [-4, -4], first_band(IPD))


def test_notice(page):
    page.goto(URL + "/#gruppen")
    page.wait_for_selector("text=Dieser EQ gilt auch für")
    notice = page.inner_text("#page-groups p.notice")
    check("the page names the other group", "Gruppe Subs" in notice and "B18" in notice, notice)
    page.click('#page-groups button:has-text("Rest")')
    page.wait_for_timeout(600)
    check("otherwise no notice", not page.locator("#page-groups p.notice").is_visible())


def main():
    with running_program(), open_browser() as browser:
        set_matrix()
        before = first_band()
        send("/gruppen", gruppen=GROUPS)
        test_shared_inputs(before)
        test_notice(browser.open_page())
        post("/gruppen", gruppen={"Rest": [f"{CVR_2}/0"]})
        is_reset = wait_until(lambda: first_band()[:2] == before[:2])
        check("without a group the EQ is as before", is_reset, (before, first_band()))
    finish()


if __name__ == "__main__":
    main()
