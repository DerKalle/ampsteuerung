# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The program hangs or is gone: the page must look old, and no command may come later."""

import signal
import time

from browser import open_browser
from checks import check, finish
from program import CVR, URL, running_program, value, wait_until

WARNING = "#connection-lost"
IS_ON_TOP = "(selector) => document.querySelector(selector).matches(':popover-open')"
"""Popovers opened after a dialog are drawn above it."""


def is_grey(page):
    return "grayscale" in page.evaluate("getComputedStyle(document.querySelector('#main')).filter")


def test_hanging_program(page, phone, program):
    mute = page.locator(".amp .mute").first
    program.process.send_signal(signal.SIGSTOP)
    page.wait_for_timeout(300)
    mute.click()
    start = time.time()
    page.wait_for_selector("#message", timeout=5000)
    text = page.inner_text("#message")
    check("the mute fails visibly within 3 s", time.time() - start < 3.2 and "Mute" in text, text)
    page.wait_for_selector(WARNING, timeout=5000)
    check("the page looks old soon", time.time() - start < 4.5 and is_grey(page))
    check("the time is shown", "Stand " in page.inner_text(WARNING), page.inner_text(WARNING))
    phone.wait_for_selector(WARNING, timeout=5000)
    check("the warning is above an open dialog", phone.evaluate(IS_ON_TOP, WARNING))
    page.wait_for_timeout(1500)
    program.process.send_signal(signal.SIGCONT)
    page.wait_for_selector(WARNING, state="hidden", timeout=5000)
    check("normal again", not is_grey(page) and "Programm" not in page.inner_text("#status"))
    page.wait_for_timeout(1500)
    check("the old mute does not come later", value(CVR, "mute/0") == 0)
    mute.click()
    check("a new one works", wait_until(lambda: value(CVR, "mute/0") == 1))


def test_ended_program(page, program):
    program.process.kill()
    program.process.wait()
    page.wait_for_selector(WARNING, timeout=5000)
    check("ended program is noticed", is_grey(page))


def main():
    with running_program() as program, open_browser() as browser:
        page = browser.open_page()
        phone = browser.open_page(width=390, height=800, is_phone=True)
        for opened in (page, phone):
            opened.goto(URL)
            opened.wait_for_selector(".amp .channel-row")
        page.click("#lock-toggle")
        phone.locator("#groups .group-card").first.tap()
        page.wait_for_timeout(500)
        check("no warning while all is well", not page.locator(WARNING).is_visible())
        test_hanging_program(page, phone, program)
        test_ended_program(page, program)
    finish()


if __name__ == "__main__":
    main()
