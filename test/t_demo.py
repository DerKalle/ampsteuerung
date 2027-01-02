# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The public demo page. Build it first: python3 web/build.py"""

import functools
import http.server
import os
import random
import threading

from browser import fill, open_browser, setup_scripts
from checks import check, finish

from ampcontrol.formats import cvr, ipd
from ampcontrol.formats.conversion import convert_channel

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


CONVERT = """async ([channel, source, target]) => {
  const body = JSON.stringify({ kanal: channel, von: source, nach: target });
  return (await fetch('/wandeln', { method: 'POST', body })).json();
}"""


def random_band(random):
    types = ["Glocke", "Glocke", "Glocke", "Low Shelf", "High Shelf", "Allpass"]
    return {
        "an": random.random() < 0.8,
        "typ": random.choice(types),
        "hz": random.choice([50, 92.5, 315, 1000, 2500, 8000]),
        "db": random.choice([-30, -14, -6, -2.5, 0, 3, 9, 14, 18]),
        "q": random.choice([0.4, 0.7, 1, 2.3, 6]),
    }


def random_channel(random, amp):
    preset = (cvr if amp == "CVR" else ipd).neutral_preset()
    channel = preset["kanaele"][0]
    channel["eq"] = [random_band(random) for _ in channel["eq"]]
    channel["hp"].update(an=True, hz=random.choice([35, 95]), typ=random.choice(["LR24", "BW18"]))
    channel["lp"].update(an=random.random() < 0.5, typ=random.choice(["Bes24", "BW24"]))
    channel["gain"] = random.choice([-40, -3, 6]) if amp == "IPD" else random.choice([31, 49])
    channel["aus"] = amp == "CVR" and random.random() < 0.2
    channel["delay"] = random.choice([0, 3.2, 19.5])
    channel["ein"]["delay"] = random.choice([0, 2])
    return channel


def is_close(a, b):
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(is_close(a[key], b[key]) for key in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(map(is_close, a, b))
    if isinstance(a, (int, float)):
        # Python rounds halves to even numbers, JavaScript rounds them up
        return abs(a - b) < max(0.11, 0.002 * abs(b))
    return a == b


def test_conversion(page):
    """The demo has its own copy of the calculation."""
    generator = random.Random(1)
    different = []
    for number in range(60):
        source, target = ("CVR", "IPD") if number % 2 else ("IPD", "CVR")
        channel = random_channel(generator, source)
        answer = page.evaluate(CONVERT, [channel, source, target])
        expected, notes = convert_channel(channel, source, target)
        if not is_close(answer.get("kanal"), expected) or answer["hinweise"] != notes:
            different.append((answer, expected, notes))
    check("converts like the program", not different, different[:1])


def press(setup, label):
    setup.locator(f'#dialog button:has-text("{label}")').click()


def test_library(page, setup):
    setup.locator('button:has-text("Für IPD umrechnen")').click()
    press(setup, "Umrechnen")
    page.wait_for_timeout(500)
    check("converted", setup.locator("#amp-type").inner_text() == "IPD")
    page.keyboard.press("Escape")
    setup.locator("#save").click()
    setup.locator('#dialog label:has-text("Name") input').fill("Mein Delay")
    press(setup, "In die Bibliothek")
    saved = setup.locator('#library button:has-text("Mein Delay")')
    saved.wait_for()
    saved.click()
    page.wait_for_timeout(300)
    message = setup.locator("#message").inner_text()
    check("saved and opened again", "geladen" in message, message)
    setup.locator('#amps button:has-text("Alle Presets sichern")').first.click()
    press(setup, "Sichern")
    setup.locator('#library button:has-text("CVR_10-10-0-21")').click()
    setup.locator('#dialog input[type="checkbox"]').first.check()
    press(setup, "überschreiben")
    page.wait_for_timeout(400)
    message = setup.locator("#message").inner_text()
    check("backed up and written back", "1 Platz geschrieben" in message, message)


def test_risks(page, setup):
    scripts = setup_scripts(page)
    setup.locator("#new-preset").click()
    press(setup, "CVR")
    page.wait_for_timeout(300)
    page.evaluate(
        """() => {
          const request = { amp: 'CVR 10.10.0.21', p: 'mute/0', wert: 0 };
          return fetch('/setzen', { method: 'POST', body: JSON.stringify(request) });
        }"""
    )
    setup.locator("#send").click()
    press(setup, "Übertragen")
    page.wait_for_timeout(900)
    text = setup.locator("#dialog").inner_text()
    asks = "Das Preset ist leer" in text and "Hochpass 95 Hz fällt weg" in text
    check("an empty preset asks", asks, text)
    press(setup, "Trotzdem übertragen")
    page.wait_for_timeout(900)
    check("and is sent after that", not setup.locator("#dialog").is_visible())
    scripts.evaluate("setupPage.markSaved()")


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
        test_library(page, setup)
        test_risks(page, setup)
        test_conversion(page)
    finish()


if __name__ == "__main__":
    main()
