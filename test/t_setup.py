# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Setup page: live changes, questions before anything gets louder, presets, curves."""

from browser import fill, open_browser, setup_scripts
from checks import check, finish
from program import CVR, URL, post, running_program, value, wait_until

from ampcontrol.formats import cvr, ipd
from ampcontrol.formats.common import PresetError

READ_TRIM = "setupPage.editor.preset.kanaele[0].trim"
READ_TRIM_IN_AMP = """async () => {
  const request = { method: "POST", headers: { "X-Amp": "1" }, body: "{}" };
  const answer = await (await fetch("/live/doc", request)).json();
  return answer.doc.kanaele[0].trim;
}"""
LOUDER_DB = 9


class Setup:
    def __init__(self, page):
        self.page = page
        self.frame = page.frame_locator("#setup")
        self.questions = []
        """Texts of the browser dialogs."""
        self.accepts_questions = True
        page.on("dialog", self._answer)

    def _answer(self, dialog):
        self.questions.append(dialog.message)
        if self.accepts_questions:
            dialog.accept()
        else:
            dialog.dismiss()

    def locator(self, selector):
        return self.frame.locator(selector)

    def text(self, selector):
        return self.locator(selector).inner_text()

    def run(self, script):
        return setup_scripts(self.page).evaluate(script)

    def set_trim(self, value):
        fill(self.locator("#field-trim"), str(value).replace(".", ","))
        self.page.wait_for_timeout(1500)


def test_load_impedance(page):
    page.wait_for_selector(".channel-grid input[inputmode=decimal]")
    field = page.locator(".channel-grid input[inputmode=decimal]").first
    fill(field, "5")
    page.wait_for_timeout(700)
    stored = page.evaluate("localStorage.getItem('ohm')")
    check("any load, 5 ohms", field.input_value() == "5" and stored, stored)
    fill(field, "0")
    page.wait_for_timeout(300)
    check("0 ohms refused", field.input_value() == "5", field.input_value())


def open_live(setup):
    setup.page.click("text=Im Setup bearbeiten")
    setup.locator('#dialog button:has-text("Live an der Anlage")').click()
    setup.locator("#live").wait_for()
    setup.page.wait_for_timeout(800)


def test_live_changes(setup):
    title = setup.text("#live-title")
    check("live shows the preset", "Preset „" in title, title)
    check("no changes at first", setup.locator("#changes").is_hidden())
    start = setup.run(READ_TRIM)
    setup.set_trim(start - LOUDER_DB)
    check("quieter without a question", not setup.questions, setup.questions)
    check("one change", setup.text("#changes") == "1 Änderung", setup.text("#changes"))
    setup.locator("#changes").click()
    check("list of changes", "Trim" in setup.text("#dialog"), setup.text("#dialog"))
    setup.locator('#dialog button:has-text("Schließen")').click()
    setup.accepts_questions = False
    setup.set_trim(start)
    asked = len(setup.questions) == 1 and "9 dB lauter" in setup.questions[0]
    check("9 dB louder asks", asked, setup.questions)
    check("no keeps the old value", setup.run(READ_TRIM) == start - LOUDER_DB)
    setup.accepts_questions = True
    setup.set_trim(start)
    check("yes changes it", len(setup.questions) == 2 and setup.run(READ_TRIM) == start)
    check("no changes left", setup.locator("#changes").is_hidden())
    test_arrow_keys(setup, start)
    test_undo_leaves_mutes(setup, start)


def test_arrow_keys(setup, start):
    for key, expected in (("ArrowDown", start - 1), ("ArrowUp", start)):
        field = setup.locator("#field-trim")
        field.press(key)
        field.press(key)
        setup.page.wait_for_timeout(1500)
        in_amp = setup.run(READ_TRIM_IN_AMP)
        check(f"{key} is sent at once", in_amp == expected, (in_amp, expected))


def test_undo_leaves_mutes(setup, start):
    """Somebody else muted an output. Undo in the setup must not open it."""
    setup.set_trim(start - 1)
    post("/setzen", amp=CVR, p="mute/0", wert=1)
    wait_until(lambda: value(CVR, "mute/0") == 1)
    setup.page.wait_for_timeout(2500)
    setup.locator("#undo").click()
    setup.page.wait_for_timeout(1500)
    is_undone = setup.run(READ_TRIM_IN_AMP) == start
    check("undo leaves the mutes alone", is_undone and value(CVR, "mute/0") == 1)
    post("/setzen", amp=CVR, p="mute/0", wert=0)
    wait_until(lambda: value(CVR, "mute/0") == 0)
    setup.page.wait_for_timeout(2500)


def test_unsaved_preset(setup):
    """An unsaved preset is parked instead of asking what to do with it."""
    setup.questions.clear()
    setup.locator("#live-end").click()
    setup.page.wait_for_timeout(400)
    check("nothing unsaved after live", setup.locator("#parked").is_hidden())
    setup.run("setupPage.changeValue('trim', -3); setupPage.redraw()")
    name = setup.run("setupPage.editor.preset.name")
    setup.run("setupPage.openPreset(setupPage.copy(setupPage.editor.preset))")
    check("parked", name in setup.text("#parked") and not setup.questions, setup.questions)
    setup.locator("#parked").click()
    is_back = setup.run("setupPage.hasUnsavedChanges()") and setup.locator("#parked").is_hidden()
    check("and back again", is_back)


def test_amps(setup):
    setup.run("setupPage.markSaved()")
    setup.locator('#amps button:has-text("Preset laden")').first.click()
    setup.locator('#dialog button:has-text("Alt5")').wait_for(timeout=15000)
    check("slots of the amplifier", "Jetzt geladen" in setup.text("#dialog"))
    setup.locator('#dialog button:has-text("Schließen")').click()
    setup.locator('#amps button[title^="Aktuellen Stand"]').nth(1).click()
    setup.page.wait_for_timeout(2500)
    active = setup.text("#amps button.active")
    check("a click on an amplifier shows its settings", "127.0.0.2" in active, active)
    check("clear labels", "Einstellungen …" in setup.text("#amps"))


def test_outputs_after_a_job(setup):
    """The page tells what was read back, because a locked preset can stay open."""
    setup.run("setupPage.markSaved()")
    setup.locator('#amps button:has-text("Preset laden")').first.click()
    setup.locator('#dialog button:has-text("Alt5")').click(timeout=15000)
    setup.locator("#load-slot").click()
    setup.locator('#message:has-text("geladen")').wait_for(timeout=15000)
    message = setup.text("#message")
    check("muted after loading", message == "„Alt5“ geladen. Die Endstufe ist stumm.", message)
    texts = setup.run(
        "async () => { const { describeOutputs } = await import('/ui/setup/read-amp.js');"
        " return [[1, 2], null].map((open) => describeOutputs({ amp: 'IPD' }, open)); }"
    )
    is_warned = "noch offen: Kanal A, B" in texts[0] and "können offen sein" in texts[1]
    check("warning if outputs are open or nobody knows", is_warned, texts)


def calculate(setup, expression):
    """Evaluate with the module filters.js as `f` and the shown preset as `preset`."""
    return setup.run(
        "async () => { const f = await import('/ui/setup/filters.js');"
        f" const {{ preset }} = setupPage.editor; return {expression}; }}"
    )


def is_close(value, expected):
    return abs(value - expected) < 0.1


def test_curves(setup):
    dashed_line = setup.locator(".with-input-eq")
    setup.run(
        """() => {
          const { editor, redraw, selectChannel } = setupPage;
          for (const channel of editor.preset.kanaele) {
            channel.ein.aus = false;
            channel.ein.eq.forEach((band) => (band.an = false));
            channel.mix.forEach((source, i) => Object.assign(source, { an: i === 0, db: 0 }));
          }
          Object.assign(editor, { showAcoustic: false, side: "output" });
          selectChannel(0);
          redraw();
        }"""
    )
    check("no line without input EQ", dashed_line.count() == 0)
    setup.run(
        """() => {
          const band = { an: true, typ: "Glocke", hz: 1000, db: -6, q: 1 };
          Object.assign(setupPage.editor.preset.kanaele[0].ein.eq[0], band);
          setupPage.selectChannel(2);
          setupPage.redraw();
        }"""
    )
    check("the line follows the matrix", dashed_line.count() == 1)
    input_level = "20 * Math.log10(Math.hypot(...f.inputResponse(preset, 2, 1000)))"
    level = calculate(setup, input_level)
    check("one input: -6 dB", is_close(level, -6), level)
    setup.run(
        "Object.assign(setupPage.editor.preset.kanaele[2].mix[1], { an: true, db: 0 })",
    )
    level = calculate(setup, input_level)
    check("half of the signal has this EQ: -2.5 dB", is_close(level, -2.5), level)
    level = calculate(setup, "f.matrixGain(preset, 2)")
    check("two inputs: +6 dB", is_close(level, 6), level)
    setup.run(
        """() => {
          const { mix } = setupPage.editor.preset.kanaele[2];
          mix[1].an = false;
          mix[0].db = -6;
        }"""
    )
    level = calculate(
        setup, "f.totalGain(preset, 2) - f.channelGain(preset.kanaele[2], preset.amp)"
    )
    check("mixer at -6 dB is in the curve", is_close(level, -6), level)


def put_limit(channel, name, value):
    """Set the value that this limit of the page (limits.js) belongs to."""
    bands = {"frequency": "hz", "eqLevel": "db", "quality": "q"}
    if name in bands:
        channel["eq"][0][bands[name]] = value
    elif name == "crossover":
        channel["hp"]["hz"] = value
    elif name == "level":
        channel["trim"] = channel["volume"] = value
    elif name == "mixer":
        channel["mix"][0]["db"] = value
    elif name in channel["schutz"]:
        channel["schutz"][name] = value
    else:
        assert name in channel, f"unknown limit {name}"
        channel[name] = value


def is_accepted(amp, name, value):
    if amp == "CVR":
        channel = cvr.neutral_channel()
        put_limit(channel, name, value)
    else:
        preset = ipd.neutral_preset()
        put_limit(preset["kanaele"][0], name, value)
    try:
        if amp == "CVR":
            cvr.channel_values(channel, check_limiters=False)
        else:
            ipd.preset_values(preset)
    except PresetError:
        return False
    return True


def test_limits(page):
    limits = page.evaluate("async () => (await import('/ui/setup/limits.js')).LIMITS")
    refused = [
        (amp, name, value)
        for amp, ranges in limits.items()
        for name, ends in ranges.items()
        for value in ends.values()
        if not is_accepted(amp, name, value)
    ]
    check("the program accepts everything that the page can set", not refused, refused)
    check("the check notices wrong limits", not is_accepted("CVR", "delay", 21))


def main():
    with running_program(), open_browser() as browser:
        page = browser.open_page(width=1400, height=950)
        setup = Setup(page)
        page.goto(f"{URL}/#amp/{CVR}")
        test_load_impedance(page)
        open_live(setup)
        test_live_changes(setup)
        test_unsaved_preset(setup)
        test_amps(setup)
        test_outputs_after_a_job(setup)
        test_curves(setup)
        test_limits(page)
    finish()


if __name__ == "__main__":
    main()
