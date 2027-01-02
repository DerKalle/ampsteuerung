# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Password dialogs at the computer and on other devices, and the protection of the page."""

import contextlib
import http.server
import threading
from pathlib import Path

from browser import open_browser, setup_scripts
from checks import check, finish
from program import PORT, URL, get, post, running_program, wait_until

NETWORK_URL = f"http://127.0.0.1:{PORT + 1}"
DIALOG = "#dialog"
PASSWORD_FIELDS = f"{DIALOG} input[type=password]"


def open_console(browser, url):
    page = browser.open_page()
    page.violations = []
    page.on(
        "console",
        lambda message: (
            page.violations.append(message.text) if "Security Policy" in message.text else None
        ),
    )
    page.goto(url + "/#programm")
    page.wait_for_selector("#access-settings:visible")
    page.wait_for_timeout(600)
    return page


def press(page, label):
    page.locator(f'{DIALOG} button:has-text("{label}")').click()
    page.wait_for_timeout(300)


def test_other_device(page):
    page.click("#access-settings")
    text = page.inner_text(DIALOG)
    check("another device explains who can set a password", "nur an dem Gerät" in text, text)
    check("and has no fields for it", page.locator(PASSWORD_FIELDS).count() == 0)
    press(page, "Abbrechen")


def set_password(page, password):
    for field in page.locator(PASSWORD_FIELDS).all():
        field.fill(password)
    press(page, "Setzen")


def test_computer(page):
    page.click("#access-settings")
    set_password(page, "test1234")
    check("the computer sets it", get("/zugang")["passwort"])
    check("and stays logged in", page.locator("#access-prompt").is_hidden())


def test_lock_other_device(page):
    page.reload()
    page.wait_for_selector("#access-prompt:visible")
    page.fill("#access-password", "test1234")
    page.press("#access-password", "Enter")
    page.wait_for_selector("#access-prompt", state="hidden")
    page.click("#access-settings")
    check("no fields for a technician either", page.locator(PASSWORD_FIELDS).count() == 0)
    press(page, "Jetzt sperren")
    check("but locking", page.locator("#access-prompt").is_visible())


def test_setup(page, url):
    page.goto(url + "/#setup")
    page.wait_for_selector("#setup:visible")
    setup = setup_scripts(page)
    setup.wait_for_selector("#cards .card")
    page.wait_for_timeout(500)
    check("the setup works in its frame", setup.locator("#chart path").count() > 0)


@contextlib.contextmanager
def foreign_site():
    """Another web site that shows our page in a frame."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802  name required by http.server
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f'<iframe src="{URL}/"></iframe>'.encode())

        def log_message(self, *_):
            """No access log."""

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_foreign_frame(browser):
    with foreign_site() as url:
        page = browser.open_page()
        page.goto(url)
        page.wait_for_timeout(1000)
        frame = page.locator("iframe").element_handle().content_frame()
        check("no frame in a foreign web site", frame.locator("#header").count() == 0)


def test_damaged_file(browser, program):
    (Path(program.data_folder) / "zugang.json").write_text("{", encoding="utf-8")
    program.process.terminate()
    program.wait_for_end()
    program.start()
    wait_until(lambda: get("/wer"))
    page = open_console(browser, URL)
    text = page.inner_text(DIALOG)
    check("the computer shows that the file is damaged", "beschädigt" in text, text)
    set_password(page, "neu12345")
    access = get("/zugang")
    check("a new password repairs it", access["passwort"] and not access["beschaedigt"], access)
    page.click("#access-settings")
    press(page, "Passwort entfernen")
    check("and can be removed", not get("/zugang")["passwort"])


def main():
    with running_program() as program, open_browser() as browser:
        post("/netz", an=True)
        computer = open_console(browser, URL)
        phone = open_console(browser, NETWORK_URL)
        test_other_device(phone)
        test_setup(phone, NETWORK_URL)
        phone.goto(NETWORK_URL + "/#programm")
        test_computer(computer)
        test_lock_other_device(phone)
        test_foreign_frame(browser)
        test_damaged_file(browser, program)
        violations = computer.violations + phone.violations
        check("the security policy blocks nothing of our pages", not violations, violations)
    finish()


if __name__ == "__main__":
    main()
