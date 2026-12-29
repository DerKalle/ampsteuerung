# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""On the phone nothing may change by swiping or by accident."""

from browser import open_browser, scrolls_sideways
from checks import check, finish
from program import CVR, URL, groups, running_program, value, wait_until

SHEET = "#group-sheet"
SLIDER = f"{SHEET} input[type=range]"
_THUMB_RADIUS = 11
MOVE_CLOCK = """() => {
  const now = Date.now;
  Date.now = () => now() + 121000;
}"""


class Finger:
    """Swipes with real touch events, which playwright does not offer."""

    def __init__(self, page):
        self._page = page
        self._session = page.context.new_cdp_session(page)

    def _send(self, kind, *points):
        touch_points = [{"x": x, "y": y} for x, y in points]
        event = {"type": kind, "touchPoints": touch_points}
        self._session.send("Input.dispatchTouchEvent", event)

    def swipe(self, x, y, dx, dy, steps=12):
        self._send("touchStart", (x, y))
        for step in range(1, steps + 1):
            self._send("touchMove", (x + dx * step / steps, y + dy * step / steps))
            self._page.wait_for_timeout(15)
        self._send("touchEnd")
        self._page.wait_for_timeout(400)


def group_level():
    return next(iter(groups().values()))["gain"]


def is_locked(page):
    return page.inner_text("#lock-toggle") == "Bedienen"


def test_overview(page):
    check("locked at the start", is_locked(page))
    has_controls = (
        page.locator("#groups input:visible").count()
        or page.locator("#page-overview .mute:visible").count()
    )
    check("overview only shows", not has_controls)
    check("no button to mute all at the top", page.locator("#header #mute-all").count() == 0)
    check("no setup in the menu", not page.locator('#nav a[href="#setup"]').is_visible())


def thumb_position(page):
    box = page.locator(SLIDER).first.bounding_box()
    share = page.locator(SLIDER).first.evaluate(
        "(slider) => (slider.value - slider.min) / (slider.max - slider.min)"
    )
    x = box["x"] + _THUMB_RADIUS + share * (box["width"] - 2 * _THUMB_RADIUS)
    return x, box["y"] + box["height"] / 2


def test_slider(page):
    finger = Finger(page)
    track_x = page.locator(SLIDER).first.bounding_box()["x"]
    thumb_x, y = thumb_position(page)
    page.touchscreen.tap(track_x + 15, y)
    page.wait_for_timeout(500)
    check("tapping the track does nothing", group_level() == 0, group_level())
    finger.swipe(track_x + 20, y, 60, 0)
    check("swiping on the track does nothing", group_level() == 0, group_level())
    finger.swipe(thumb_x, y, 8, 150)
    check("scrolling over the thumb does nothing", group_level() == 0, group_level())
    finger.swipe(thumb_x, y, -60, 0)
    check("dragging the thumb works", wait_until(lambda: -20 < group_level() < -1, 5))


def test_group_sheet(page):
    page.locator("#groups .group-card").first.tap()
    page.wait_for_timeout(400)
    is_open = page.locator(SHEET).is_visible()
    step_down = page.locator(f"{SHEET} .stepper button").first
    check("sheet opens locked", is_open and step_down.is_disabled())
    page.locator(f'{SHEET} button:has-text("Bedienen")').tap()
    page.wait_for_timeout(400)
    test_slider(page)
    before = group_level()
    page.wait_for_timeout(1000)
    step_down.tap()
    is_lower = wait_until(lambda: group_level() == before - 0.5, 5)
    check("minus is exactly 0.5 dB", is_lower, (before, group_level()))
    page.locator(f'{SHEET} button:has-text("Rückgängig")').tap()
    page.wait_for_timeout(500)
    page.locator(f"{SHEET} .mute").tap()
    check("mute in the sheet", wait_until(lambda: value(CVR, "mute/0") == 1))
    page.locator(f'{SHEET} button:has-text("Fertig")').tap()
    page.wait_for_timeout(300)
    text = page.locator("#groups .group-card").first.inner_text()
    check("the card shows it", "tumm" in text, text)


def test_automatic_lock(page):
    page.evaluate(MOVE_CLOCK)
    page.wait_for_timeout(5600)
    check("locks after two minutes", is_locked(page))


def test_message(page):
    """The message about the lock must neither cover the menu nor come while scrolling."""
    message = page.locator("#message")
    page.goto(URL + "/#gruppen")
    page.wait_for_timeout(800)
    box = page.locator("#page-groups .stepper button").first.bounding_box()
    Finger(page).swipe(box["x"] + 10, box["y"] + 10, 0, -120)
    check("scrolling over locked buttons says nothing", not message.is_visible())
    page.evaluate("document.querySelector('#main').scrollTop = 0")
    page.locator("#page-groups .segmented button").nth(1).tap(force=True)
    page.wait_for_timeout(200)
    check("tapping explains the lock", message.is_visible())
    box = message.bounding_box()
    check("at the top", box["y"] + box["height"] < 200, box)
    page.locator('#nav a[href="#programm"]').tap()
    page.wait_for_timeout(300)
    check("the menu works at once", page.locator("#page-program").is_visible())
    page.wait_for_timeout(2600)
    check("the message disappears", not message.is_visible())


def test_amp_page(page):
    page.goto(f"{URL}/#amp/{CVR}")
    page.wait_for_timeout(900)
    details = page.locator(".channel-panel .channel-details:visible")
    check("channels are collapsed", details.count() == 0)
    page.locator(".channel-header").nth(1).tap()
    page.wait_for_timeout(300)
    check("one channel open", details.count() == 1)
    check("no scrolling sideways", not scrolls_sideways(page))


def main():
    with running_program(), open_browser() as browser:
        page = browser.open_page(width=390, height=780, is_phone=True)
        page.goto(URL)
        page.wait_for_selector(".amp .channel-row")
        page.wait_for_timeout(600)
        test_overview(page)
        test_group_sheet(page)
        test_automatic_lock(page)
        test_message(page)
        test_amp_page(page)
    finish()


if __name__ == "__main__":
    main()
