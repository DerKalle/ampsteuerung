# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""One way through all pages of the program with mouse and phone."""

import gzip
import json
import re
import time
import urllib.request

from browser import open_browser, scrolls_sideways, setup_scripts
from checks import check, finish
from program import (
    CVR,
    PORT,
    URL,
    amp,
    amps,
    groups,
    is_settled,
    post,
    running_program,
    value,
    wait_until,
)

ALL = "Alle"


def first_mutes():
    return [entry["ist"]["mute/0"] for entry in amps()]


def test_overview(page):
    mute = page.locator(".amp .mute").first
    is_locked = page.inner_text("#lock-toggle") == "Bedienen"
    check("locked at the start", mute.is_disabled() and is_locked)
    page.click("#lock-toggle")
    page.wait_for_timeout(300)
    mute.click()
    check("mute", wait_until(lambda: value(CVR, "mute/0") == 1))
    page.wait_for_timeout(300)
    mute.click()
    wait_until(is_settled)
    page.click(f'#groups .group-card >> [aria-label="Verhältnis Top zu Sub {ALL} niedriger"]')
    check("balance of a group", wait_until(lambda: groups()[ALL]["balance"] == -0.5))
    page.wait_for_timeout(1200)
    page.click("#undo")
    check("undo", wait_until(lambda: groups()[ALL]["balance"] == 0))


def test_mute_all(page):
    check("not in the header", page.locator("#header #mute-all").count() == 0)
    page.click('a[href="#programm"]')
    page.click("#mute-all")
    page.wait_for_timeout(200)
    asks = first_mutes() == [0] * 4 and "Rack" in page.inner_text("#dialog")
    check("asks before", asks, page.inner_text("#dialog"))
    page.click("#dialog .active")
    check("all muted", wait_until(lambda: first_mutes() == [1] * 4))
    page.wait_for_timeout(600)
    page.click("#mute-all")
    page.click("#dialog .primary")
    check("open again", wait_until(lambda: first_mutes() == [0] * 4))


def test_amp_page(page):
    page.click("#nav-amps a >> nth=0")
    time.sleep(28)  # The charts need some points
    count = page.locator("#page-amp svg").count()
    check("four charts", count == 4, count)


def test_eq_chart(page):
    page.click('a[href="#gruppen"]')
    page.wait_for_timeout(500)
    chart = page.locator("#page-groups svg").bounding_box()
    handle = page.locator('circle[data-band="0"]').last.bounding_box()
    page.mouse.move(handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2)
    page.mouse.down()
    x, y = chart["x"] + chart["width"] * 0.4, chart["y"] + chart["height"] * 0.7
    page.mouse.move(x, y, steps=8)
    page.mouse.up()
    is_lower = wait_until(lambda: groups()[ALL]["A"][0]["db"] < -4 and is_settled())
    check("dragging a band of the EQ", is_lower, groups()[ALL]["A"][0])


def test_change_of_band(page):
    """Plus and minus must start from the band that is selected now."""
    post("/gruppe/eq", gruppe=ALL, band=0, hz=100, db=6, q=1)
    post("/gruppe/eq", gruppe=ALL, band=1, hz=1000, db=0, q=1)
    page.wait_for_timeout(1500)
    bands = page.locator("#page-groups .band-buttons button")
    plus = page.locator('[aria-label="Anhebung höher"]')
    bands.nth(0).click()
    plus.click()
    page.wait_for_timeout(200)
    bands.nth(1).click()
    plus.click()
    page.wait_for_timeout(800)
    levels = [band["db"] for band in groups()[ALL]["A"][:2]]
    check("each band keeps its own level", levels == [6.5, 0.5], levels)


def test_new_group(page):
    page.wait_for_timeout(1200)
    page.click('summary:has-text("Kanäle auf Gruppen")')
    page.fill('[aria-label="Name der neuen Gruppe"]', "Subs")
    page.click("text=Anlegen")
    choices = page.locator("label.assignment-row select")
    choices.nth(1).select_option("Subs")
    choices.nth(3).select_option("Subs")
    # Meanwhile another device changes the groups
    others = [channel for channel in groups()[ALL]["kanaele"] if channel != f"{CVR}/0"]
    post("/gruppen", gruppen={ALL: others, "Neu": [f"{CVR}/0"]})
    page.wait_for_timeout(1200)
    page.click("text=Einteilung übernehmen")
    is_created = wait_until(lambda: len(groups()["Subs"]["kanaele"]) == 2)
    check("new group", is_created, list(groups()))
    kept = groups().get("Neu", {}).get("kanaele") == [f"{CVR}/0"]
    check("the change of the other device stays", kept, groups())


def test_setup(page):
    page.click("#nav-amps a >> nth=0")
    page.click("text=Im Setup bearbeiten")
    setup = page.frame_locator("#setup")
    setup.locator("text=Stand in Ruhe bearbeiten").click(timeout=15000)
    setup.locator(".tab").first.wait_for()
    page.wait_for_timeout(2500)
    name = setup.locator("#preset-name").input_value()
    check("the setup shows the amplifier", name != "Neu", name)
    check("all amplifiers in the list", setup.locator("#amps b").count() == 4)
    setup.locator("button", has_text="Live …").first.click()
    setup.locator("#dialog button.primary").click()
    setup.locator("#live").wait_for(timeout=15000)
    page.wait_for_timeout(1500)
    page.click('a[href="#uebersicht"]')
    page.wait_for_timeout(1000)
    check("the overview goes on meanwhile", amp(CVR)["alter_ms"] < 500)
    page.click('a[href="#setup"]')
    page.wait_for_timeout(500)
    check("the setup stays as it was", setup.locator("#live").is_visible())
    setup.locator("#live-end").click()
    check("nothing is unsaved", not setup_scripts(page).evaluate("setupPage.hasUnsavedChanges()"))


def test_network(page):
    page.click('a[href="#programm"]')
    page.click("#network-access")
    page.wait_for_timeout(700)
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT + 1}/wer") as answer:
        is_open = answer.status == 200
    address = page.inner_text("#network-address")
    check("open for phones", is_open and "http://" in address, address)
    url = re.search(r"http://[\d.]+:\d+", address)[0]
    request = urllib.request.Request(url + "/stand", headers={"Accept-Encoding": "gzip"})
    with urllib.request.urlopen(request) as answer:
        sent = answer.read()
    content = gzip.decompress(sent)
    is_smaller = "amps" in json.loads(content) and len(sent) < len(content) / 3
    check("compressed for phones", is_smaller, f"{len(sent)} of {len(content)} bytes")


def test_phone(page):
    page.goto(URL)
    page.wait_for_selector(".amp .channel-row")
    for name in ("uebersicht", f"amp/{CVR}", "gruppen", "programm"):
        page.goto(f"{URL}/#{name}")
        page.wait_for_timeout(800)
        check(f"phone: no scrolling sideways in {name}", not scrolls_sideways(page))


def test_end(page, program):
    page.click("#quit")
    page.click("#dialog .primary")
    page.wait_for_selector("text=Programm beendet")
    check("end", program.wait_for_end())


def main():
    with running_program() as program, open_browser() as browser:
        wait_until(lambda: all(entry["name"] for entry in amps()))
        page = browser.open_page()
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto(URL)
        page.wait_for_selector(".amp .channel-row")
        time.sleep(3)
        test_overview(page)
        test_mute_all(page)
        test_amp_page(page)
        test_eq_chart(page)
        test_change_of_band(page)
        test_new_group(page)
        test_setup(page)
        test_network(page)
        test_phone(browser.open_page(width=390, height=800, is_phone=True))
        test_end(page, program)
    finish()


if __name__ == "__main__":
    main()
