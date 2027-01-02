# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The question before more than +6 dB: how much louder a live change of a CVR gets."""

import copy

from checks import check, finish

from ampcontrol.formats import cvr
from ampcontrol.protocol.transfer_risks import largest_increase


def channels(inputs=1):
    """Four neutral channels, output 1 fed by so many inputs."""
    result = [cvr.neutral_channel() for _ in range(cvr.CHANNELS)]
    for channel in result:
        channel["ein"]["aus"] = False
    for index, source in enumerate(result[0]["mix"]):
        source.update(an=index < inputs, db=0.0)
    return result


def put(side, number, type_, hz, db, q):
    side["eq"][number].update(an=True, typ=type_, hz=float(hz), db=float(db), q=float(q))


def increase(before, after):
    presets = ({"amp": "CVR", "kanaele": channels} for channels in (before, after))
    return largest_increase(*presets, 0)


def is_close(result, decibels, hz=None, tolerance=0.1):
    return abs(result[0] - decibels) < tolerance and (hz is None or abs(result[1] / hz - 1) < 0.05)


def test_mixed_inputs():
    for inputs in (1, 2, 4):
        before = channels(inputs)
        after = copy.deepcopy(before)
        put(after[inputs - 1]["ein"], 0, "Glocke", 1000, 7, 1)
        result = increase(before, after)
        check(f"+7 dB on one of {inputs} inputs are 7 dB", is_close(result, 7, 1000), result)


def test_deep_narrow_cuts():
    for hz, db, q in ((25, -12, 10), (21.8, -10.5, 8), (33.5, -9.8, 21.8), (50, -40, 5)):
        before, after = channels(), channels()
        put(before[0], 0, "Glocke", hz, db, q)
        put(after[0], 1, "Glocke", 2000, -1, 1)
        result = increase(before, after)
        check(f"{db} dB at {hz} Hz switched off", is_close(result, -db, hz), result)


def test_below_20_hz():
    before, after = channels(), channels()
    put(after[0], 0, "Low Shelf", 20, 11.9, 1)
    result = increase(before, after)
    check("low shelf at 20 Hz", result[0] > 11.5 and result[1] < 10, result)


def test_cancellation():
    before, after = channels(2), channels(2)
    before[1]["ein"]["delay"] = 5.0
    result = increase(before, after)
    check("delay of an input removed", result[0] > 15 and 80 < result[1] < 120, result)
    before, after = channels(2), channels(2)
    put(before[1]["ein"], 0, "Allpass", 100, 0, 1)
    result = increase(before, after)
    check("all pass of an input removed", result[0] > 15 and 80 < result[1] < 120, result)
    before, after = channels(2), channels(2)
    before[1]["ein"]["delay"], after[1]["ein"]["delay"] = 5.0, 5.1
    result = increase(before, after)
    check("a small change of the delay does not ask", result[0] < 6, result)


def test_same_everywhere():
    before, after = channels(2), channels(2)
    after[0]["trim"] = 9.0
    result = increase(before, after)
    check("trim: no frequency", is_close(result, 9) and result[1] == 0, result)


def test_other_input():
    before, after = channels(1), channels(1)
    after[0]["mix"][0]["an"], after[0]["mix"][1]["an"] = False, True
    result = increase(before, after)
    check("another input with the same level is not louder", is_close(result, 0), result)
    before[0]["mix"][0]["an"] = False
    result = increase(before, after)
    check("an output without input was silent", result[0] > 100, result)


def main():
    test_mixed_inputs()
    test_deep_narrow_cuts()
    test_below_20_hz()
    test_cancellation()
    test_same_everywhere()
    test_other_input()
    finish()


if __name__ == "__main__":
    main()
