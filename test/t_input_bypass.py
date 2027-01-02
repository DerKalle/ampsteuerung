# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Switching on a bypassed input EQ of the CVR on the page of the groups."""

import time

from browser import open_browser
from checks import check, finish
from program import (
    CVR,
    URL,
    amp,
    groups,
    is_settled,
    post,
    running_program,
    send,
    undo,
    value,
    values,
    wait_until,
)

BYPASSED = [1, 1, 1, 1]
OLD_FILTER_HZ = 200
GROUP_FILTER_HZ = 315


def bypass_all_inputs():
    """With an old filter in input 1 that would start to work again."""
    answer = post("/live/start", ip="127.0.0.1")
    preset = answer["doc"]
    band = {"an": True, "typ": "Glocke", "hz": OLD_FILTER_HZ, "db": -5, "q": 1}
    preset["kanaele"][0]["ein"]["eq"][0].update(band)
    for channel in preset["kanaele"]:
        channel["ein"]["aus"] = True
    post("/live/setzen", preset=preset, nr=answer["nr"], ja=True)
    post("/live/ende")
    is_done = wait_until(lambda: values(CVR, "einaus") == BYPASSED)
    check("all inputs bypassed", is_done, values(CVR, "einaus"))


def test_readings():
    group = next(iter(groups()))
    send("/gruppe/eq", gruppe=group, band=1, hz=GROUP_FILTER_HZ, db=-6, q=1.4)
    wait_until(lambda: amp(CVR)["mess"].get("ein_aus") and value(CVR, "eqdb/0/1") == -6)
    time.sleep(1.5)
    bypassed = amp(CVR)["mess"]["ein_aus"]
    frequencies = [band["hz"] for band in bypassed[0]]
    check("names the old filter, not the group EQ", frequencies == [OLD_FILTER_HZ], bypassed)


def test_button(page):
    button = page.locator('button:has-text("Eingangs-EQ einschalten")')
    button.wait_for()
    check("locked like everything else", button.is_disabled())
    page.click("#lock-toggle")
    page.wait_for_timeout(600)
    button.click()
    text = page.inner_text("#dialog")
    names_filter = f"{OLD_FILTER_HZ} Hz" in text and str(GROUP_FILTER_HZ) not in text
    check("asks and names the old filter", names_filter, text)
    page.click("#dialog .primary")
    used_inputs = {source[0] for output in amp(CVR)["mess"]["weg"] for source in output["q"]}
    wanted = [int(place not in used_inputs) for place in range(4)]
    is_done = wait_until(lambda: values(CVR, "einaus") == wanted and is_settled())
    check("switched on, but only used inputs", is_done, values(CVR, "einaus"))
    page.wait_for_timeout(1800)
    notice = page.locator("#page-groups .notice.row")
    text = notice.inner_text() if notice.is_visible() else ""
    check("no notice for this amplifier any more", "CVR Rack links" not in text, text)


def main():
    with running_program(), open_browser() as browser:
        bypass_all_inputs()
        test_readings()
        page = browser.open_page(width=1200, height=900)
        page.goto(URL + "/#gruppen")
        test_button(page)
        undo()
        is_undone = wait_until(lambda: values(CVR, "einaus") == BYPASSED)
        check("undo", is_undone, values(CVR, "einaus"))
    finish()


if __name__ == "__main__":
    main()
