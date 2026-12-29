# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The EQ of a group is visible in the setup: as dashed line and in the EQ of the input."""

from browser import open_browser, setup_scripts
from checks import check, finish
from program import (
    CVR,
    URL,
    amp,
    groups,
    post,
    running_program,
    send,
    value,
    wait_until,
)

EDIT = "Stand in Ruhe bearbeiten"
LIVE = "Live an der Anlage"
READ_INPUT_BANDS = """
  setupPage.editor.preset.kanaele[0].ein.eq
    .filter((band) => band.an && band.db)
    .map((band) => [Math.round(band.hz), band.db])
"""


def switch_input_eq_on():
    answer = post("/live/start", ip="127.0.0.1")
    preset = answer["doc"]
    for channel in preset["kanaele"]:
        channel["ein"]["aus"] = False
    post("/live/setzen", preset=preset, nr=answer["nr"], ja=True)
    post("/live/ende")
    is_done = wait_until(lambda: not amp(CVR)["eq_aus"])
    check("input EQ is on", is_done, amp(CVR)["eq_aus"])


def test_setup(page, mode):
    page.goto(f"{URL}/#amp/{CVR}")
    page.reload()
    page.click("text=Im Setup bearbeiten")
    setup = page.frame_locator("#setup")
    setup.locator(f'#dialog button:has-text("{mode}")').click()
    page.wait_for_timeout(3000)
    check(f"{mode}: dashed line", setup.locator(".with-input-eq").count() == 1)
    bands = setup_scripts(page).evaluate(READ_INPUT_BANDS)
    check(f"{mode}: filter in the input EQ", [315, -6] in bands, bands)
    if mode == LIVE:
        setup.locator("#live-end").click()


def main():
    with running_program(), open_browser() as browser:
        send("/gruppe/eq", gruppe=next(iter(groups())), band=1, hz=315, db=-6, q=1.4)
        check("EQ in the amplifier", value(CVR, "eqdb/0/1") == -6, amp(CVR)["ist"])
        check("a bypassed input EQ is reported", "Eingangs-EQ aus" in amp(CVR)["eq_aus"])
        switch_input_eq_on()
        page = browser.open_page(width=1300, height=900)
        page.on("dialog", lambda dialog: dialog.accept())
        test_setup(page, EDIT)
        test_setup(page, LIVE)
    finish()


if __name__ == "__main__":
    main()
