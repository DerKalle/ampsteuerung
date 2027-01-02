# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Keyboard, back button, small screens, names of groups, and what the page says about faults."""

import json

from browser import open_browser
from checks import check, finish
from program import (
    CVR,
    IPD,
    URL,
    amp,
    groups,
    post,
    running_program,
    send,
    value,
    wait_until,
)
from t_connection import IS_ON_TOP

ALL = "Alle"
NEW_NAME = '[aria-label="Name der neuen Gruppe"]'


def press(page, label, key):
    page.locator(f'input[aria-label="{label}"]').press(key)
    page.wait_for_timeout(1200)


def test_keys(page):
    send("/setzen", amp=CVR, p="gain/0", wert=-40)
    page.goto(f"{URL}/#amp/{CVR}")
    page.wait_for_timeout(1200)
    for key, expected in (("End", -40), ("PageUp", -39.5), ("ArrowUp", -39), ("PageDown", -39.5)):
        press(page, "Pegel Kanal 1", key)
        level = value(CVR, "gain/0")
        check(f"{key}: at most one step", level == expected, level)
    send("/setzen", amp=CVR, p="gain/0", wert=0)


def test_names_for_screen_readers(page):
    page.goto(URL + "/#uebersicht")
    page.wait_for_timeout(500)
    names = page.locator("#page-overview .mute").evaluate_all(
        "(nodes) => nodes.map((node) => node.getAttribute('aria-label'))"
    )
    is_clear = len(set(names)) == len(names) and "Mute CVR Rack links, Kanal 1 Top" in names[1]
    check("every mute has its own name", is_clear, names)


def test_password_dialog(page):
    page.goto(URL + "/#programm")
    page.click("#access-settings")
    page.fill('[aria-label="Neues Passwort"]', "a")
    page.fill('[aria-label="Wiederholen"]', "b")
    page.press('[aria-label="Wiederholen"]', "Enter")
    page.wait_for_selector("#message", timeout=2000)
    check("enter confirms", "gleich" in page.inner_text("#message"))
    check("the message is above the dialog", page.evaluate(IS_ON_TOP, "#message"))
    page.keyboard.press("Escape")


def test_damaged_address(page):
    page.goto(URL + "/#%")
    page.reload()
    page.wait_for_selector(".amp .channel-row", timeout=4000)
    check("damaged address shows the overview", page.locator("#page-overview").is_visible())


def test_new_group(page):
    page.goto(URL + "/#gruppen")
    page.click('summary:has-text("Kanäle auf Gruppen")')
    page.press(NEW_NAME, "Enter")
    check("empty name is explained", "Namen" in page.inner_text("#message"))
    page.locator(NEW_NAME).press_sequentially("Su")
    send("/gruppen", gruppen={ALL: groups()[ALL]["kanaele"][1:]})
    page.wait_for_timeout(600)
    page.keyboard.type("bs")
    check("another device does not stop typing", page.input_value(NEW_NAME) == "Subs")
    page.keyboard.press("Enter")
    page.click("text=Einteilung übernehmen")
    check("empty group is explained", "Subs" in page.inner_text("#message"))
    page.locator("label.assignment-row select").nth(1).select_option("Subs")
    page.goto(URL + "/#uebersicht")
    page.goto(URL + "/#gruppen")
    page.wait_for_selector("text=Noch nicht übernommen")
    page.click("text=Einteilung übernehmen")
    check("the draft survives another page", wait_until(lambda: "Subs" in groups()), groups())
    page.wait_for_selector("text=Noch nicht übernommen", state="hidden")


def test_rename(page):
    page.click('#page-groups .tabs button:has-text("Subs")')
    page.click('#page-groups summary:has-text("Mehr")')
    page.click("text=Umbenennen …")
    page.fill('[aria-label="Neuer Name"]', "Bass")
    page.press('[aria-label="Neuer Name"]', "Enter")
    check("renamed", wait_until(lambda: list(groups()) == [ALL, "Bass"]), list(groups()))
    page.wait_for_timeout(500)
    selected = page.inner_text("#page-groups .tabs .selected")
    check("and still selected", selected == "Bass", selected)


def test_standby(page):
    """The program leaves the IPD alone for 12 s on purpose."""
    page.goto(f"{URL}/#amp/{IPD}")
    page.wait_for_timeout(500)
    post("/power", amp=IPD, an=False)
    is_silent = wait_until(lambda: amp(IPD)["vorb"] and amp(IPD)["alter_ms"] > 2500, 12)
    page.wait_for_timeout(300)
    text = page.inner_text("#page-amp")
    is_calm = "Standby in" in text and "keine Daten" not in text + page.inner_text("#status")
    check("no alarm while waiting", is_silent and is_calm, text[:300])
    page.click("text=Standby abbrechen")
    was_cancelled = wait_until(lambda: amp(IPD)["vorb"] is None and not amp(IPD)["standby"])
    check("standby can be cancelled", was_cancelled)


def test_faults(page):
    """Overload cannot be simulated in the other process, so change the answer."""

    def add_faults(route):
        state = route.fetch().json()
        state["amps"][0]["mess"]["stoerung"] = ["", "DC-Schutz", "", "DC-Schutz"]
        state["amps"][1]["alter_ms"] = 3000
        state["amps"][2]["alter_ms"] = 6000
        route.fulfill(body=json.dumps(state), content_type="application/json")

    page.route("**/stand", add_faults)
    page.goto(URL + "/#uebersicht")
    page.wait_for_timeout(1500)
    text = page.inner_text("#alerts")
    check("faults of the channels", "Kanal 2, 4: DC-Schutz" in text, text)
    cards = page.locator(".amp")
    check(
        "also at the channel",
        "DC-Schutz" in cards.nth(0).locator(".channel-status").nth(1).inner_text(),
    )
    removable = [cards.nth(i).locator('button:has-text("Entfernen")').is_visible() for i in (1, 2)]
    check("remove only when the program accepts it", removable == [False, True], removable)
    page.unroute("**/stand")


def test_small_phone(browser, width, height):
    page = browser.open_page(width=width, height=height, is_phone=True)
    page.goto(URL + "/#gruppen")
    page.wait_for_timeout(400)
    page.goto(URL + "/#uebersicht")
    page.wait_for_selector("#groups .group-card")
    page.locator("#groups .group-card").first.tap()
    page.wait_for_timeout(400)
    sheet = page.locator("#group-sheet").bounding_box()
    mute = page.locator("#group-sheet .mute").bounding_box()
    is_visible = mute["y"] + mute["height"] <= min(height, sheet["y"] + sheet["height"])
    check(f"{width}x{height}: mute without scrolling", is_visible, (sheet, mute))
    page.go_back()
    page.wait_for_timeout(400)
    closed = not page.locator("#group-sheet").is_visible()
    stays = page.locator("#page-overview").is_visible() and page.url.endswith("#uebersicht")
    check("back only closes the dialog", closed and stays, page.url)
    page.go_back()
    page.wait_for_timeout(400)
    check("then back changes the page", page.locator("#page-groups").is_visible(), page.url)


def main():
    with running_program(), open_browser() as browser:
        page = browser.open_page()
        page.goto(URL)
        page.wait_for_selector(".amp .channel-row")
        page.click("#lock-toggle")
        test_keys(page)
        test_names_for_screen_readers(page)
        test_password_dialog(page)
        test_damaged_address(page)
        test_standby(page)
        test_faults(page)
        test_small_phone(browser, 360, 640)
        test_small_phone(browser, 800, 360)
        test_new_group(page)
        test_rename(page)
    finish()


if __name__ == "__main__":
    main()
