# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The button that switches an amplifier in standby on, in the overview."""

from browser import open_browser
from checks import check, finish
from program import (
    CVR,
    IPD,
    URL,
    amp,
    is_settled,
    run_job,
    running_program,
    value,
    wait_until,
)

POWER_BUTTON = 'button:has-text("Einschalten")'


def switch_on(page, card):
    card.locator(POWER_BUTTON).click()
    page.click("#dialog .primary")


def test_locked(page, card):
    is_offered = card.locator(POWER_BUTTON).is_visible()
    check("offered while the page is locked", is_offered and is_locked(page))
    box = card.locator(".mute").first.bounding_box()
    page.mouse.click(box["x"] + 9, box["y"] + 9)
    message = page.inner_text("#message")
    check("a locked button explains itself", "Bedienen" in message, message)


def is_locked(page):
    return page.inner_text("#lock-toggle") == "Bedienen"


def test_power_buttons(page, mute_before):
    cvr_card = page.locator(".amp", has_text="CVR Rack links")
    test_locked(page, cvr_card)
    switch_on(page, cvr_card)
    is_back = wait_until(
        lambda: not amp(CVR)["standby"] and value(CVR, "mute/0") == mute_before, 40
    )
    check("CVR on, outputs as before", is_back)
    page.wait_for_timeout(700)
    check("the page is unlocked now", not is_locked(page))
    switch_on(page, page.locator(".amp", has_text="IPD Delay"))
    check("IPD on", wait_until(lambda: not amp(IPD)["standby"], 30))
    wait_until(is_settled, 30)
    page.wait_for_timeout(500)
    check("the button is gone", not cvr_card.locator(POWER_BUTTON).is_visible())
    cvr_card.locator(".mute").first.click()
    check("mute works", wait_until(lambda: value(CVR, "mute/0") == 1 - mute_before))


def main():
    with running_program(), open_browser() as browser:
        mute_before = value(CVR, "mute/0")
        for amp_id in (CVR, IPD):
            run_job("/amp/strom", amp_id, an=False)
        wait_until(lambda: amp(CVR)["standby"] and amp(IPD)["standby"])
        page = browser.open_page()
        page.goto(URL)
        page.wait_for_timeout(1500)
        test_power_buttons(page, mute_before)
    finish()


if __name__ == "__main__":
    main()
