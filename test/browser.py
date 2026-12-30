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
        return page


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


def setup_scripts(page):
    """Frame of the setup inside the console page, for evaluate()."""
    return page.locator("#setup").element_handle().content_frame()


def scrolls_sideways(page):
    return page.evaluate(
        "(({ scrollWidth, clientWidth }) => scrollWidth > clientWidth)"
        "(document.querySelector('#main'))"
    )
