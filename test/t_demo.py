# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The public demo page. Build it first: python3 web/build.py"""

import functools
import http.server
import os
import threading

from browser import fill, open_browser, setup_scripts
from checks import check, finish

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web", "neu")
AMP_PAGE = "#amp/CVR 10.10.0.21"
READ_FIRST_MUTE = "fetch('/stand').then((r) => r.json()).then((s) => s.amps[0].ist['mute/0'])"
READ_GROUP_BAND = "fetch('/stand').then((r) => r.json()).then((s) => s.regie.gruppen.Main.A[1].db)"
READ_INPUT_BANDS = """
  setupPage.editor.preset.kanaele[0].ein.eq
    .filter((band) => band.an)
    .map((band) => [band.hz, band.db])
"""


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        """The requests are not interesting."""


def start_server():
    handler = functools.partial(_QuietHandler, directory=FOLDER)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://localhost:{server.server_address[1]}/index.html"


def open_setup(page, mode):
    page.click("text=Im Setup bearbeiten")
    setup = page.frame_locator("#setup")
    setup.locator(f'#dialog button:has-text("{mode}")').click()
    page.wait_for_timeout(1000)
    return setup


def test_group_eq_in_setup(page):
    setup = open_setup(page, "Stand in Ruhe")
    scripts = setup_scripts(page)
    bands = scripts.evaluate(READ_INPUT_BANDS)
    dashed_line = setup.locator(".with-input-eq")
    check("EQ of the group", dashed_line.count() == 1 and [315, -3] in bands, bands)
    scripts.evaluate("setupPage.selectChannel(1); setupPage.redraw()")
    names_inputs = "Eingänge 1+2" in setup.locator("#chart").inner_html()
    check("also at the sub, from two inputs", dashed_line.count() == 1 and names_inputs)


def test_standby(page):
    page.locator("#lock-toggle").click()
    page.locator('#page-amp button:has-text("In den Standby")').click()
    page.locator("#dialog .primary").click()
    page.wait_for_timeout(900)
    page.locator('#page-amp button:has-text("Einschalten")').click()
    text = page.inner_text("#dialog")
    check("standby names the channels that will open", "Danach offen: 1" in text, text)
    page.locator("#dialog .primary").click()
    page.wait_for_timeout(900)
    check("open again", page.evaluate(READ_FIRST_MUTE) == 0)


def test_taking_back(page):
    """The same questions as in the program, see t_take_back.py and t_stays_quiet.py."""
    channel = "CVR 10.10.0.21/0"
    levels = page.evaluate(
        """async (channel) => {
          const post = (path, request) =>
            fetch(path, { method: 'POST', body: JSON.stringify(request) }).then((r) => r.json());
          const level = async () => (await readState()).amps[0].ist['gain/0'];
          const readState = () => fetch('/stand').then((r) => r.json());
          const result = {};
          await post('/gruppe/gain', { gruppe: 'Main', wert: -30 });
          const before = await level();
          const { Main, ...others } = (await readState()).regie.gruppen;
          const kept = Object.entries(others).map(([name, group]) => [name, group.kanaele]);
          const rest = Main.kanaele.filter((key) => key !== channel);
          const gruppen = { Main: rest, Neu: [channel], ...Object.fromEntries(kept) };
          await post('/gruppen', { gruppen });
          const { Neu } = (await readState()).regie.gruppen;
          result.regrouped = [before, await level(), Neu.gain, Neu.A[1].db];
          result.limit = (await post('/gruppe/gain', { gruppe: 'Main', wert: 12 })).fehler;
          result.highest = (await readState()).regie.gruppen.Main.gain;
          await post('/stand/speichern', { name: 'Eins' });
          await post('/setzen', { amp: 'CVR 10.10.0.21', p: 'mute/1', wert: 1 });
          result.undo = (await readState()).regie.rueckgaengig;
          result.lines = (await post('/stand/vergleich', { name: 'Eins' })).zeilen;
          result.refused = await post('/stand/laden', { name: 'Eins', zeilen: [] });
          return result;
        }""",
        channel,
    )
    check("regrouping keeps level and EQ", levels["regrouped"] == [-33, -33, -30, -3], levels)
    is_limited = levels["highest"] == 3 and "Main links, Main rechts sind am" in levels["limit"]
    check("highest level of a group", is_limited, levels)
    line = "Main links Kanal 2: stumm → offen"
    check("undo names what opens", levels["undo"]["fragen"] == [line], levels["undo"])
    check("differences in plain German", levels["lines"] == [line], levels["lines"])
    check("loads only what was shown", levels["refused"].get("zeilen") == [line], levels)
    page.wait_for_timeout(400)
    page.click("#undo")
    page.click("#dialog .primary")
    page.wait_for_timeout(300)
    message = page.inner_text("#message")
    check("taken back", message == "Zurückgenommen: Main links Kanal 2 stumm", message)
    check("names the missing amplifier", "weiter: Monitor 3+4" in ask_mute_all(page))


def ask_mute_all(page):
    page.click('a[href="#programm"]')
    page.click("#mute-all")
    text = page.inner_text("#dialog")
    page.click('#dialog button:has-text("Abbrechen")')
    return text


def test_live(page, setup, questions):
    title = setup.locator("#live-title").inner_text()
    check("live shows the preset", "Top12 + Sub18" in title, title)
    check("and readings", "Ausgang" in setup.locator("#live-channels").inner_text())
    fill(setup.locator("#field-trim"), "-9")
    page.wait_for_timeout(900)
    changes = setup.locator("#changes").inner_text()
    check("channels with the same name change together", changes == "2 Änderungen", changes)
    fill(setup.locator("#field-trim"), "0")
    page.wait_for_timeout(900)
    asked = len(questions) == 1 and "9 dB lauter" in questions[0]
    check("asks before it gets louder", asked, questions)


def test_live_input_eq(page, setup):
    scripts = setup_scripts(page)
    setup.locator("#show-input").click()
    page.wait_for_timeout(300)
    scripts.evaluate(
        """() => {
          const { changeValue, editor, redraw, selectChannel } = setupPage;
          const band = { an: true, typ: "Glocke", hz: 1000, db: -5, q: 1 };
          changeValue("ein.aus", false);
          changeValue("ein.eq.0", band);
          editor.side = "output";
          selectChannel(0);
          redraw();
        }"""
    )
    page.wait_for_timeout(800)
    check("input EQ as dashed line", setup.locator(".with-input-eq").count() == 1)
    scripts.evaluate(
        """() => {
          const { changeValue, editor, redraw } = setupPage;
          const bands = editor.preset.kanaele[0].ein.eq;
          changeValue(`ein.eq.${bands.findIndex((band) => band.hz === 315)}.db`, -7);
          redraw();
        }"""
    )
    page.wait_for_timeout(900)
    level = page.evaluate(READ_GROUP_BAND)
    check("a change in the setup appears in the group", level == -7, level)
    setup.locator("#live-end").click()


def test_presets(page, setup):
    scripts = setup_scripts(page)
    scripts.evaluate("setupPage.markSaved()")
    setup.locator("#find-amps").click()
    page.wait_for_timeout(700)
    setup.locator('#amps button:has-text("Preset laden")').first.click()
    setup.locator('#dialog button:has-text("Monitor 12")').click()
    setup.locator("#load-slot").click()
    page.wait_for_timeout(900)
    name = scripts.evaluate("setupPage.editor.preset.name")
    check("preset loaded", name == "Monitor 12", name)
    setup.locator("#assemble").first.click()
    choices = setup.locator("#dialog select")
    choices.nth(1).select_option("Top12_95")
    choices.nth(3).select_option("Sub18_95")
    setup.locator("#dialog button.primary").click()
    page.wait_for_timeout(900)
    name = scripts.evaluate("setupPage.editor.preset.kanaele[1].name")
    check("preset assembled from speakers", name == "Sub18_95", name)
    setup.locator("#send").click()
    setup.locator('#dialog button:has-text("Übertragen")').click()
    page.wait_for_timeout(900)
    message = setup.locator("#message").inner_text()
    has_dialog = setup.locator("#dialog").is_visible()
    check("sent, without a second dialog", "angekommen" in message and not has_dialog, message)


def test_rename_group(page, url):
    page.goto(url + "#gruppen")
    page.wait_for_timeout(500)
    page.click('#page-groups summary:has-text("Mehr")')
    page.click("text=Umbenennen …")
    page.fill('[aria-label="Neuer Name"]', "Saal")
    page.press('[aria-label="Neuer Name"]', "Enter")
    page.wait_for_timeout(600)
    selected = page.inner_text("#page-groups .tabs .selected")
    check("group renamed", selected == "Saal", selected)


def main():
    url = start_server()
    with open_browser() as browser:
        page = browser.open_page(width=1300, height=900)
        questions = []

        def accept(dialog):
            questions.append(dialog.message)
            dialog.accept()

        page.on("dialog", accept)
        page.goto(url)
        page.wait_for_selector(".amp .channel-row")
        page.goto(url + AMP_PAGE)
        page.wait_for_timeout(700)
        test_group_eq_in_setup(page)
        page.goto(url)
        page.reload()
        page.goto(url + AMP_PAGE)
        page.wait_for_timeout(700)
        test_standby(page)
        setup = open_setup(page, "Live an der Anlage")
        test_live(page, setup, questions)
        test_live_input_eq(page, setup)
        test_presets(page, setup)
        page.goto(url)
        page.reload()
        page.wait_for_selector(".amp .channel-row")
        test_taking_back(page)
        other_page = browser.open_page()
        other_page.goto(url)
        other_page.click("#lock-toggle")
        test_rename_group(other_page, url)
    finish()


if __name__ == "__main__":
    main()
