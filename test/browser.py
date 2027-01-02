# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Chrome for the tests of the user interface. Needs the package playwright."""

import contextlib

from checks import check
from playwright.sync_api import sync_playwright

_CHROME = "/usr/bin/google-chrome"


class Browser:
    def __init__(self, chrome):
        self._chrome = chrome
        self.errors = []
        """Faults in the scripts of all pages."""

    def open_page(self, *, width=1280, height=860, is_phone=False):
        context = self._chrome.new_context(
            viewport={"width": width, "height": height}, has_touch=is_phone, is_mobile=is_phone
        )
        page = context.new_page()
        page.on("pageerror", lambda error: self.errors.append(error.stack))
        page.on("console", self._note_violation)
        return page

    def _note_violation(self, message):
        is_violation = "Content Security Policy" in message.text
        # A test lets a foreign page try to frame ours
        if is_violation and "frame-ancestors" not in message.text:
            self.errors.append(message.text)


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


@contextlib.contextmanager
def open_browser():
    with sync_playwright() as playwright:
        chrome = playwright.chromium.launch(executable_path=_CHROME, args=["--no-sandbox"])
        browser = Browser(chrome)
        yield browser
        chrome.close()
    check("no faults in the scripts", not browser.errors, browser.errors[:5])


def fill(field, text):
    """Type into a field and leave it, as a user does."""
    field.fill(text)
    field.press("Tab")


def wait_for(page, condition, seconds=30):
    """Like wait_for_function of playwright, which our Content-Security-Policy forbids."""
    for _ in range(seconds * 20):
        if page.evaluate(condition):
            return
        page.wait_for_timeout(50)
    raise TimeoutError(condition)


def setup_scripts(page):
    """Frame of the setup inside the console page, for evaluate()."""
    return page.locator("#setup").element_handle().content_frame()


def scrolls_sideways(page):
    return page.evaluate(
        "(({ scrollWidth, clientWidth }) => scrollWidth > clientWidth)"
        "(document.querySelector('#main'))"
    )
