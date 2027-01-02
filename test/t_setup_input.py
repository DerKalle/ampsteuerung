# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Typing, clicking and touching in the setup: nothing gets lost when the page changes meanwhile."""

from browser import Finger, fill, open_browser
from checks import check, finish
from program import CVR, URL, post, running_program, value, wait_until

from ampcontrol.formats import ipd
from ampcontrol.protocol.ipd.loudness import largest_increase

READ_TRIMS = "setupPage.editor.preset.kanaele.map((channel) => channel.trim)"
READ_BAND = "setupPage.editor.preset.kanaele[setupPage.editor.channel].eq[0]"
NEW_BAND = "{ an: true, typ: 'Glocke', hz: 1000, db: 0, q: 1 }"
IS_FOCUSED = "(element) => element === document.activeElement"
COMPARE_LEVELS = """async ([before, after]) => {
  const f = await import('/ui/setup/filters.js');
  const level = (preset, hz) => {
    const { ein: input } = preset.kanaele[0];
    const response = (part) =>
      20 * Math.log10(Math.hypot(...f.filterResponse(part, hz, 'IPD')));
    return f.totalGain(preset, 0) + response(preset.kanaele[0]) + response(input);
  };
  return Math.max(...f.FREQUENCIES.map((hz) => level(after, hz) - level(before, hz)));
}"""


def open_setup(browser, **size):
    page = browser.open_page(**size)
    page.goto(URL + "/setup")
    page.wait_for_function("window.setupPage?.isReady()")
    page.wait_for_timeout(500)
    return page


def reset(page):
    page.evaluate("setupPage.markSaved()")
    page.reload()
    page.wait_for_function("window.setupPage?.isReady()")


# ---------- Clicks right after typing ----------


def test_click_after_typing(page, press):
    """press(locator): click or tap"""
    page.locator("#field-trim").fill("-5")
    press(page.locator(".tab").nth(1))
    page.locator("#field-trim").fill("-20")
    page.locator("#field-trim").press("Tab")
    trims = page.evaluate(READ_TRIMS)
    check("the click on channel 2 counts", trims == [-5, -20, 0, 0], trims)
    targets = {
        "Polarität gedreht": "setupPage.editor.preset.kanaele[1].invert",
        "Im Preset stumm": "!setupPage.editor.preset.kanaele[1].offen",
    }
    for number, (label, is_set) in enumerate(targets.items()):
        page.locator("#field-trim").fill(str(-6 - number))
        press(page.locator(f'label:has-text("{label}") input'))
        check(f"{label} right after typing", page.evaluate(is_set))
    for number, label in enumerate(("Als Box ablegen", "Nach Regel setzen", "Für IPD umrechnen")):
        page.locator("#field-trim").fill(str(-8 - number))
        press(page.locator(f'button:has-text("{label}")'))
        check(f"{label} right after typing", page.locator("#dialog").is_visible())
        page.keyboard.press("Escape")


def press_slowly(page):
    """A person holds the button longer than the page needs to change."""

    def press(locator):
        locator.scroll_into_view_if_needed()
        box = locator.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        page.wait_for_timeout(80)
        page.mouse.up()
        page.wait_for_timeout(50)

    return press


# ---------- Keyboard ----------


def test_focus(page):
    for name, selector, key in (
        ("checkbox", 'label:has-text("Noise Gate") input', "Space"),
        ("band", '[aria-label="Band 3 an"]', "Space"),
        ("type", '[aria-label="Band 3 Typ"]', "ArrowDown"),
        ("channel", ".tab >> nth=2", "Enter"),
        ("link", "#linked input >> nth=1", "Space"),
    ):
        element = page.locator(selector)
        element.focus()
        element.press(key)
        check(f"the focus stays: {name}", element.evaluate(IS_FOCUSED))


def test_refused_number(page):
    field = page.locator("#field-trim")
    before = field.input_value()
    fill(field, "99")
    check("a number out of range is refused", field.input_value() == before, field.input_value())
    field.fill("7")
    field.press("ArrowUp")
    check("arrow keys start at the value", field.input_value() != "8", field.input_value())


# ---------- Presets ----------


def test_parked_presets(page):
    for name in ("Eins", "Zwei", "Drei"):
        page.evaluate("setupPage.openPreset(setupPage.copy(setupPage.editor.preset))")
        fill(page.locator("#preset-name"), name)
    seen = []
    for _ in range(4):
        seen.append(page.locator("#preset-name").input_value())
        page.locator("#parked").click()
    is_complete = seen == ["Drei", "Zwei", "Eins", "Neu"]
    check("all unsaved presets can be reached, the last one first", is_complete, seen)
    page.evaluate("setupPage.editor.parked = []")


def start_transfer(page):
    page.locator("#find-amps").click()
    page.locator('#amps button:has-text("127.0.0.1")').wait_for()
    page.locator("#send").click()
    page.locator("#dialog").get_by_role("button", name="Übertragen").click()


def test_transfer_dialog(page):
    """The empty preset asks in the same dialog. Escape must not hide a running job."""
    start_transfer(page)
    button = page.locator('#dialog button:has-text("Trotzdem übertragen")')
    button.wait_for()
    text = page.inner_text("#dialog")
    check("the dialog names the risk", "Das Preset ist leer" in text, text)
    page.locator('#dialog label:has-text("Stumm lassen")').click()
    check("another choice asks anew", button.count() == 0)
    page.locator("#dialog button.primary").click()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    check("Escape keeps the dialog during the job", page.locator("#dialog").is_visible())
    page.locator("#dialog").wait_for(state="hidden")
    message = page.inner_text("#message")
    check("sent muted without a question", "Alle Ausgänge stumm" in message, message)


def test_name_question(page):
    page.locator("#send").click()
    page.locator('#dialog label:has-text("Auf einem Presetplatz")').click()
    page.locator('#dialog button:has-text("speichern")').wait_for()
    page.locator('#dialog label:has-text("Name in der") input').fill("Test \U0001f600")
    page.locator("#dialog button.primary").click()
    page.wait_for_timeout(2500)
    message = page.inner_text("#message")
    check("an impossible name is refused", "ohne Emoji" in message, message)
    is_on_top = page.evaluate("document.querySelector('#message').matches(':popover-open')")
    check("above the dialog", is_on_top)
    page.keyboard.press("Escape")


# ---------- Live ----------


def set_mute(channel, is_muted):
    post("/setzen", amp=CVR, p=f"mute/{channel}", wert=int(is_muted))
    wait_until(lambda: value(CVR, f"mute/{channel}") == int(is_muted))


def test_typing_live(page):
    """Another device mutes an output while somebody is typing."""
    fill(page.locator("#field-trim"), "0")
    page.wait_for_timeout(600)
    set_mute(3, False)
    page.wait_for_timeout(2500)
    page.locator("#field-trim").click()
    page.keyboard.type("-1")
    set_mute(3, True)
    is_shown = page.locator('.live-channel button:has-text("STUMM")')
    page.wait_for_function("!setupPage.editor.preset.kanaele[3].offen")
    page.keyboard.type("2")
    page.keyboard.press("Tab")
    trim = page.evaluate(READ_TRIMS)[0]
    check("a half-typed number stays", trim == -12, trim)
    check("and the mute is shown", is_shown.count() >= 1)


def test_locked_fields(page):
    for name in ("#field-gain", "#field-hp-hz", "#field-schutz-peak_v"):
        check(f"live: {name} is disabled", page.locator(name).is_disabled())
    for name in ("#field-trim", "#field-eq-0-db", "#field-delay"):
        check(f"live: {name} works", page.locator(name).is_enabled())
    check(
        "live: routing is disabled", page.locator('[aria-label^="Eingang für"]').first.is_disabled()
    )
    answer = page.evaluate(
        """async () => {
          const request = (body) => ({
            method: 'POST', headers: { 'X-Amp': '1' }, body: JSON.stringify(body),
          });
          const { doc: preset, nr } = await (await fetch('/live/doc', request({}))).json();
          preset.kanaele[0].gain += 1;
          preset.kanaele[0].hp.hz = 77;
          return (await fetch('/live/setzen', request({ preset, nr }))).json();
        }"""
    )
    check("the program names them in German", "Gain, Weichen" in answer["fehler"], answer)


def test_silent_amp(page):
    """The program waits up to 12 s for the amplifier. Meanwhile its readings get old."""

    def answer_late(route):
        page.wait_for_timeout(3000)
        route.continue_()

    def answer_with_old_readings(route):
        answer = route.fetch()
        route.fulfill(response=answer, json={**answer.json(), "alter": 3})

    page.route("**/live/setzen", answer_late)
    page.route("**/live", answer_with_old_readings)
    fill(page.locator("#field-trim"), "-14")
    wait_for_message(page, "Noch nicht in der Endstufe")
    check("a change that did not arrive is reported", page.locator("#message").is_visible())
    page.unroute("**/live")
    wait_for_message(page, "jetzt in der Endstufe")
    check("and when it arrived", True)


def wait_for_message(page, text):
    page.wait_for_function(f"document.querySelector('#message').textContent.includes('{text}')")


def test_live(page):
    page.locator('#amps button:has-text("Live")').first.click()
    page.locator('#dialog button:has-text("Live starten")').click()
    page.locator("#live").wait_for()
    page.on("dialog", lambda dialog: dialog.accept())
    page.wait_for_timeout(600)
    test_typing_live(page)
    test_locked_fields(page)
    test_silent_amp(page)
    page.locator("#live-end").click()
    check("usable again after live", page.locator("#field-gain").is_enabled())


# ---------- Phone ----------


def handle_position(page):
    page.locator("#chart").scroll_into_view_if_needed()
    box = page.locator("#chart .handle").first.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def test_chart_by_touch(page):
    page.evaluate(f"setupPage.changeValue('eq.0', {NEW_BAND}); setupPage.redraw()")
    finger = Finger(page)
    x, y = handle_position(page)
    before = page.evaluate("scrollY")
    finger.swipe(x, y, 0, -60)
    band = page.evaluate(READ_BAND)
    check("a swipe over the chart moves no band", band["db"] == 0, band)
    check("but scrolls the page", page.evaluate("scrollY") > before + 20)
    x, y = handle_position(page)
    page.touchscreen.tap(x + 12, y + 8)
    page.wait_for_timeout(200)
    selected = page.evaluate("setupPage.editor.selectedBand")
    check("a tap beside the handle selects it", selected == 0, selected)
    x, y = handle_position(page)
    before = page.evaluate("scrollY")
    finger.swipe(x, y, 0, -25)
    band = page.evaluate(READ_BAND)
    check("then it can be dragged", band["db"] > 3, band)
    after = page.evaluate("scrollY")
    check("and the page stays", abs(after - before) < 2, (before, after))


def test_sizes(page):
    boxes = page.locator("#cards input[type=checkbox]").evaluate_all(
        "(boxes) => boxes.map((box) => Math.min(box.offsetWidth, box.offsetHeight))"
    )
    check("checkboxes are large enough", min(boxes) >= 24, boxes)


# ---------- Calculation ----------


def test_ipd_loudness(page):
    """The program calculates like the chart."""
    before, after = ipd.neutral_preset(), ipd.neutral_preset()
    bands = after["kanaele"][0]["eq"], after["kanaele"][0]["ein"]["eq"]
    bands[0][0].update(an=True, typ="Low Shelf", hz=120, db=7, q=12)
    bands[0][1].update(an=True, typ="High Shelf", hz=6000, db=-4, q=6)
    bands[0][2].update(an=True, typ="Notch", hz=900, q=3)
    bands[1][0].update(an=True, typ="Glocke", hz=90, db=5, q=1.4)
    after["kanaele"][0]["mix"][1]["an"] = True
    expected = page.evaluate(COMPARE_LEVELS, [before, after])
    increase, frequency = largest_increase(before, after, 0)
    is_close = abs(increase - expected) < 0.1 and 60 < frequency < 110
    check("IPD level as in the chart", is_close, (increase, expected, frequency))


def main():
    with running_program(), open_browser() as browser:
        page = open_setup(browser)
        test_ipd_loudness(page)
        test_click_after_typing(page, press_slowly(page))
        test_focus(page)
        test_refused_number(page)
        test_parked_presets(page)
        reset(page)
        test_transfer_dialog(page)
        test_name_question(page)
        test_live(page)
        phone = open_setup(browser, width=390, height=800, is_phone=True)
        test_sizes(phone)
        test_click_after_typing(phone, lambda locator: locator.tap())
        test_chart_by_touch(phone)
    finish()


if __name__ == "__main__":
    main()
