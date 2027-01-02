# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""How much louder a CVR gets by a change of its settings."""

from ...formats import cvr
from ...formats.comparison import Input, Output, find_largest_increase
from ...formats.response import filter_frequencies, filter_response


def _filter(values, name, types, keys):
    code = values[name + "_type"]
    if code < 0:
        return {"an": False}
    return {"an": True, "typ": types[code], **{key: values[f"{name}_{key}"] for key in keys}}


def _crossover(values, name):
    return _filter(values, name, cvr.CROSSOVER_TYPES, ("hz",))


def _band(values, name):
    return _filter(values, name, cvr.EQ_TYPES, ("hz", "db", "q"))


def _filters(values, side):
    return {
        "aus": values[side + "_bypass"],
        "hp": _crossover(values, f"{side}{cvr.HIGH_PASS}"),
        "lp": _crossover(values, f"{side}{cvr.LOW_PASS}"),
        "eq": [_band(values, f"{side}{band}") for band in range(1, cvr.EQ_BANDS + 1)],
    }


def _describe_output(channels, output):
    """The input EQ is before the mixer, so each input has its own."""
    values = channels[output]
    filters = _filters(values, "out")
    frequencies = filter_frequencies(filters)
    inputs = {}
    sources = [i for i in range(cvr.INPUTS) if values[f"mix{i}"][1]] or [output]
    for i in sources:
        input_filters = _filters(channels[i], "in")
        frequencies |= filter_frequencies(input_filters)
        inputs[i] = Input(
            level=values[f"mix{i}"][0],
            respond=filter_response(input_filters, "CVR"),
            delay_ms=channels[i]["input_delay"],
        )
    return Output(values["trim"], filter_response(filters, "CVR"), inputs, frequencies)


def largest_increase(before, after, output):
    """Largest increase at an output: (dB, Hz). Hz is 0 if the change is the same everywhere.

    before, after: for each channel {field: value}. Also finds cuts that were switched off.
    """
    return find_largest_increase(_describe_output(before, output), _describe_output(after, output))
