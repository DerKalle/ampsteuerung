# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""What the page says before something opens or gets louder: undo, saved states, all muted, end."""

from browser import open_browser
from checks import check, finish
from program import (
    CVR,
    URL,
    amps,
    groups,
    is_settled,
    post,
    running_program,
    send,
    value,
    values,
    wait_until,
)

ALL = "Alle"
RENDER_MS = 500


def set_value(name, new_value):
    send("/setzen", amp=CVR, p=name, wert=new_value)


def dialog_text(page):
    page.wait_for_timeout(200)
    return page.inner_text("#dialog")


def test_undo(page):
    set_value("gain/0", -3)
    page.wait_for_timeout(RENDER_MS)
    title = page.get_attribute("#undo", "title")
    check("the button names the step", title == "Rückgängig: CVR Rack links Kanal 1 Pegel", title)
    page.click("#undo")
    page.wait_for_timeout(RENDER_MS)
    message = page.inner_text("#message")
    is_done = "Zurückgenommen: CVR Rack links Kanal 1 Pegel" in message
    check("small steps without a question", is_done and not page.is_visible("#dialog"), message)
    set_value("mute/1", 1)
    page.wait_for_timeout(RENDER_MS)
    page.click("#undo")
    text = dialog_text(page)
    check("asks before it opens", "CVR Rack links Kanal 2: stumm → offen" in text, text)
    check("and waits", value(CVR, "mute/1") == 1)
    set_value("mute/2", 1)  # Another device
    page.click("#dialog .primary")
    page.wait_for_timeout(RENDER_MS)
    message = page.inner_text("#message")
    is_refused = "Inzwischen" in message and values(CVR, "mute")[1:3] == [1, 1]
    check("refused if somebody did something else", is_refused, message)
    send("/gruppe/mute", gruppe=ALL, an=False)


def test_group_level(page):
    page.goto(URL + "/#uebersicht")
    post("/gruppe/gain", gruppe=ALL, wert=12)
    wait_until(is_settled)
    loudest = max(level for entry in amps() for level in values(entry["id"], "gain"))
    check("as loud as possible", abs(loudest) < 0.1, loudest)
    send("/gruppe/gain", gruppe=ALL, wert=-30)
    check("and back", groups()[ALL]["gain"] == -30)


def test_saved_state(page):
    page.goto(URL + "/#programm")
    page.fill("#snapshot-name", "Eins")
    page.click("#save-snapshot")
    wait_until(lambda: not page.input_value("#snapshot-name"))  # Emptied when it is saved
    set_value("gain/0", -50)
    page.wait_for_timeout(RENDER_MS)
    page.click("#compare-snapshot")
    page.wait_for_timeout(RENDER_MS)
    lines = page.locator("#snapshot-diff li")
    is_plain = lines.count() == 1 and "Kanal 1: Pegel −50 →" in lines.first.inner_text()
    check("differences in plain German", is_plain, lines.all_inner_texts())
    send("/alles/stumm", an=True)
    page.click("#load-snapshot")
    page.wait_for_timeout(RENDER_MS)
    texts = lines.all_inner_texts()
    is_refused = all(values(CVR, "mute")) and "stumm → offen" in texts[0]
    check("not loaded, the new list is shown", is_refused, texts)
    page.click("#load-snapshot")
    check("loaded after that", wait_until(lambda: not any(values(CVR, "mute"))))


def test_mute_all_with_missing_amp(page):
    post("/anlage/ip", amp="CVR", ip="127.0.0.9")
    page.wait_for_timeout(2 * RENDER_MS)
    page.click("#mute-all")
    text = dialog_text(page)
    is_named = "spielen vielleicht weiter: 127.0.0.9" in text and "sofort still" not in text
    check("names amplifiers that may go on playing", is_named, text)
    page.click("#dialog .active")
    check("the others are muted", wait_until(lambda: all(values(CVR, "mute"))))
    post("/anlage/weg", amp="CVR 127.0.0.9")


def test_end(page, program):
    set_value("mute/0", 0)
    page.wait_for_timeout(RENDER_MS)
    page.click("#quit")
    text = dialog_text(page)
    is_named = "Kanal 1: Pegel −30" in text and "Kanal 2" not in text
    check("the end names what gets louder", is_named and "bleiben stumme" in text, text)
    page.click('#dialog button:has-text("Programmstart")')
    page.wait_for_selector("text=Programm beendet", timeout=30000)
    check("end", program.wait_for_end())
    program.start(knows_addresses=False)
    wait_until(lambda: len(amps()) == 4 and is_settled(), 25)
    check("muted outputs stayed muted", values(CVR, "mute") == [0, 1, 1, 1], values(CVR, "mute"))


def main():
    with running_program() as program, open_browser() as browser:
        wait_until(lambda: all(entry["name"] for entry in amps()))
        page = browser.open_page()
        page.goto(URL)
        page.wait_for_selector(".amp .channel-row")
        page.click("#lock-toggle")
        test_undo(page)
        test_group_level(page)
        test_saved_state(page)
        test_mute_all_with_missing_amp(page)
        test_end(page, program)
    finish()


if __name__ == "__main__":
    main()
