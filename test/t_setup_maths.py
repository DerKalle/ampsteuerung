# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Setup page: curves as in the program, limiter rule, filter types, conversion of presets."""

import json

from browser import open_browser, setup_scripts
from checks import check, finish
from program import URL, running_program

from ampcontrol.formats import cvr, ipd
from ampcontrol.formats.response import decibels, filter_response

FREQUENCIES = [20 * 1.3**i for i in range(27)]


def band(type_, hz, db, q):
    return {"an": True, "typ": type_, "hz": hz, "db": db, "q": q}


def crossover(type_, hz):
    return {"an": True, "typ": type_, "hz": hz}


def sample_parts():
    """(amplifier, part) with every kind of filter that both calculations know."""
    bands = {
        "CVR": [
            band("Glocke", 60, -9, 7),
            band("Glocke", 14000, 6, 1),
            band("Low Shelf", 150, 5, 0.8),
            band("High Shelf", 6000, -7, 2),
            band("Allpass", 900, 0, 0),
        ],
        "IPD": [
            band("Glocke", 14000, 6, 1),
            band("Low Shelf", 150, 5, 12),
            band("High Shelf", 6000, -7, 20),
            band("Allpass", 900, 0, 1),
        ],
    }
    types = {"CVR": cvr.CROSSOVER_TYPES, "IPD": ipd.CROSSOVER_TYPES.values()}
    for amp, names in types.items():
        for type_ in names:
            yield (
                amp,
                {"hp": crossover(type_, 90), "lp": crossover(type_, 3000), "eq": bands[amp]},
            )


def test_same_curves(frame):
    """The page and the program have their own formulas, which must not drift apart."""
    largest = 0
    for amp, part in sample_parts():
        shown = frame.evaluate(
            """async ({ part, amp, frequencies }) => {
              const { filterResponse } = await import('/ui/setup/filters.js');
              return frequencies.map((f) => filterResponse(part, f, amp));
            }""",
            {"part": part, "amp": amp, "frequencies": FREQUENCIES},
        )
        respond = filter_response(part, amp)
        for frequency, (real, imaginary) in zip(FREQUENCIES, shown):
            ratio = complex(real, imaginary) / respond(frequency)
            largest = max(largest, abs(decibels(ratio)), abs(ratio - 1))
    check("same curves in page and program", largest < 0.001, largest)


def test_rule_never_rounds_up(frame):
    highest = frame.evaluate(
        """async () => {
          const rule = await import('/ui/setup/limiter-rule.js');
          let highest = 0;
          for (let power = 10; power <= 1200; power++) {
            for (const impedance of [2, 4, 5, 8, 16]) {
              const data = { power, impedance, frequency: 40, amp: 'CVR' };
              const wanted = rule.limiterFromRule(data);
              const cvr = rule.toCvrLimiter(wanted);
              const ipd = rule.toIpdLimiter(wanted);
              highest = Math.max(
                highest,
                cvr.rms_v / wanted.rms,
                cvr.peak_v / wanted.peak,
                10 ** (ipd.komp_dbv / 20) / wanted.rms,
                (10 ** (ipd.limit_dbv / 20) * Math.SQRT2) / wanted.peak,
              );
            }
          }
          return highest;
        }"""
    )
    check("limits of the rule are never rounded up", 0.99 < highest < 1.000001, highest)


def open_preset(frame, preset):
    frame.evaluate("(preset) => setupPage.openPreset(preset)", preset)


def read_channel(frame):
    return frame.evaluate("setupPage.editor.preset.kanaele[0]")


def test_rule_moves_make_up_gain(setup, frame):
    for gain, make_up, expected in ((-10, 6, (-4, 0)), (-45, -6, (-48, -3)), (10, 6, (12, 0))):
        preset = ipd.neutral_preset()
        channel = preset["kanaele"][0]
        channel["gain"] = gain
        channel["schutz"]["komp_gain"] = make_up
        open_preset(frame, preset)
        is_shown = "Aufholverstärkung" in setup.locator("main").first.inner_text()
        setup.locator('button:has-text("Nach Regel setzen")').click()
        setup.locator('#dialog button:has-text("Übernehmen")').click()
        channel = read_channel(frame)
        result = (channel["gain"], channel["schutz"]["komp_gain"])
        check(f"gain {gain}, make-up {make_up}", is_shown and result == expected, result)


def test_filter_type(setup, frame):
    open_preset(frame, cvr.neutral_preset())
    frame.evaluate(
        "() => { setupPage.changeValue('eq.0',"
        " { an: true, typ: 'Glocke', hz: 200, db: 6, q: 5 }); setupPage.redraw(); }"
    )
    choice = setup.locator('[aria-label="Band 1 Typ"]')
    choice.select_option("Low Shelf")
    check("a shelf starts with S 1", read_channel(frame)["eq"][0]["q"] == 1)
    frame.evaluate("setupPage.changeValue('eq.0.q', 3)")
    choice.select_option("High Shelf")
    check("another shelf keeps its slope", read_channel(frame)["eq"][0]["q"] == 3)
    setup.locator("#undo").click()
    setup.locator("#undo").click()
    setup.locator("#undo").click()
    first = read_channel(frame)["eq"][0]
    check("one step back per change", (first["typ"], first["q"]) == ("Glocke", 5), first)


def test_conversion(setup, frame):
    preset = cvr.neutral_preset()
    top, sub = preset["kanaele"][:2]
    top.update(name="Top", hp=crossover("LR24", 90))
    top["schutz"]["peak_v"] = 90.0
    sub.update(name="Sub", hp=crossover("LR48", 40))
    sub["mix"] = [{"an": i < 2, "db": [-20, -26, 0, 0][i]} for i in range(4)]
    open_preset(frame, preset)
    setup.locator('button:has-text("umrechnen")').first.click()
    setup.locator('#dialog button:has-text("Umrechnen")').click()
    setup.locator('#dialog:has-text("Umgerechnet")').wait_for()
    hints = setup.locator("#dialog li").all_inner_texts()
    channels = frame.evaluate("setupPage.editor.preset.kanaele")
    check("only hints about the sub", hints and all("Sub: " in hint for hint in hints), hints)
    check("sub muted, top open", [c["offen"] for c in channels] == [True, False], hints)
    check("own mix is kept", [s["db"] for s in channels[1]["mix"][:2]] == [-20, -26])
    setup.locator('#dialog button:has-text("Schließen")').click()


def test_pasted_part(frame):
    """A part that gets much louder mutes the channel it is pasted into."""
    open_preset(frame, ipd.neutral_preset())
    part = {"hp": crossover("LR48", 80), "lp": {"an": False, "typ": "LR24", "hz": 19900}}
    content = {"art": "daten", "teil": "weichen", "amp": "CVR", "name": "x", "daten": part}
    frame.evaluate(
        """async (content) => {
          const { openContent } = await import('/ui/setup/files.js');
          await openContent(content, 'x');
        }""",
        json.loads(json.dumps(content)),
    )
    channel = read_channel(frame)
    is_muted = channel["hp"]["typ"] == "LR24" and not channel["offen"]
    check("pasted crossover with less protection is muted", is_muted, channel["hp"])


def main():
    with running_program(), open_browser() as browser:
        page = browser.open_page(width=1400, height=950)
        page.goto(f"{URL}/#setup")
        setup = page.frame_locator("#setup")
        setup.locator("#assemble").first.wait_for(state="attached")
        frame = setup_scripts(page)
        test_same_curves(frame)
        test_rule_never_rounds_up(frame)
        test_rule_moves_make_up_gain(setup, frame)
        test_filter_type(setup, frame)
        test_conversion(setup, frame)
        test_pasted_part(frame)
    finish()


if __name__ == "__main__":
    main()
