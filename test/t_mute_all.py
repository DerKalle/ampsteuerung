# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The button "Alles stumm" always asks. It also works if a channel was opened meanwhile."""

from browser import open_browser
from checks import check, finish
from program import (
    CVR,
    IPD,
    URL,
    amps,
    is_settled,
    post,
    running_program,
    send,
    value,
    values,
    wait_until,
)


def are_all_muted():
    return all(all(values(entry["id"], "mute")) for entry in amps())


def wait_until_all_muted():
    return wait_until(are_all_muted)


def is_first_open():
    return value(CVR, "mute/0") == 0


def press_and_confirm(page):
    page.click("#mute-all")
    page.wait_for_timeout(300)
    page.click("#dialog .active")


def test_button(page):
    page.click("#mute-all")
    page.click('#dialog button:has-text("Abbrechen")')
    page.wait_for_timeout(500)
    check("cancel does nothing", is_first_open())
    press_and_confirm(page)
    check("all muted", wait_until_all_muted())
    page.wait_for_timeout(500)
    post("/setzen", amp=CVR, p="mute/0", wert=0)
    wait_until(is_first_open)
    page.wait_for_timeout(500)
    label = page.inner_text("#mute-all")
    check("one channel open: button mutes again", label == "Alles stumm …", label)
    press_and_confirm(page)
    check("second time", wait_until_all_muted())
    page.wait_for_timeout(600)
    label = page.inner_text("#mute-all")
    check("then it offers to open again", label == "Wieder an …", label)
    page.click("#mute-all")
    page.click("#dialog .primary")
    wait_until(lambda: is_first_open() and is_settled())
    is_only_last_open = values(CVR, "mute") == [0, 1, 1, 1] and value(IPD, "mute/0") == 1
    check("opens only what the second time muted", is_only_last_open, values(CVR, "mute"))


def test_twice_in_a_row(page):
    post("/alles/stumm", an=True)
    send("/alles/stumm", an=True)
    post("/alles/stumm", an=False)
    check("pressed twice still knows what was open", wait_until(is_first_open))
    page.wait_for_timeout(500)
    press_and_confirm(page)
    wait_until_all_muted()
    page.wait_for_timeout(300)
    page.click("#undo")
    page.click("#dialog .primary")
    check("undo", wait_until(is_first_open) and value(CVR, "mute/1") == 1)


def main():
    with running_program(), open_browser() as browser:
        page = browser.open_page()
        page.goto(URL + "/#programm")
        page.wait_for_selector("#mute-all")
        page.click("#lock-toggle")
        page.wait_for_timeout(500)
        test_button(page)
        test_twice_in_a_row(page)
    finish()


if __name__ == "__main__":
    main()
