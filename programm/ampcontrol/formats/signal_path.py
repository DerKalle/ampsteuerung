# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Way of the signal through an amplifier: inputs, mixer, filters and level of each output."""

from . import ipd
from .comparison import Input, Output
from .response import filter_frequencies, filter_response

USUAL_CVR_GAIN = 33.0
MIXER_OFF_DB = {"CVR": -79.9, "IPD": -47.9}
"""Below this the amplifiers mean "off"."""
IPD_ANALOG_INPUTS = 2


def total_level(channel, amp):
    """Gain from input to output in dB. Parts without a level get the usual one of the CVR."""
    if amp == "CVR":
        gain = channel.get("gain", USUAL_CVR_GAIN)
        return gain + channel.get("trim", 0) + channel.get("volume", 0)
    if "gain" not in channel:
        return USUAL_CVR_GAIN
    input_ = channel.get("ein", {})
    make_up_gains = (side.get("schutz", {}).get("komp_gain", 0) for side in (channel, input_))
    return ipd.FIXED_GAIN + channel["gain"] + input_.get("gain", 0) + sum(make_up_gains)


def active_inputs(channel, amp):
    """{number: dB} of the inputs that reach the output. Analog and AES carry the same signal."""
    active = {}
    for number, mixer in enumerate(channel["mix"]):
        if mixer["an"] and mixer["db"] > MIXER_OFF_DB[amp]:
            way = number % IPD_ANALOG_INPUTS if amp == "IPD" else number
            active[way] = max(mixer["db"], active.get(way, mixer["db"]))
    return active


def describe_channel(channel, amp, inputs=None):
    """inputs: {number: (level in dB, settings of this input)}. They are not in a single channel."""
    own = filter_response(channel, amp)
    frequencies = filter_frequencies(channel)
    respond = own
    if inputs is None:
        inputs = {0: (0, channel.get("ein", {}) if amp == "CVR" else {})}
    if amp == "IPD" and "ein" in channel:
        # The EQ of an input belongs to the channel. It is behind the mixer
        at_input = filter_response(channel["ein"], amp)
        frequencies |= filter_frequencies(channel["ein"])

        def respond(frequency):
            return own(frequency) * at_input(frequency)

    ways = {}
    for number, (level, settings) in inputs.items():
        frequencies |= filter_frequencies(settings)
        ways[number] = Input(level, filter_response(settings, amp), settings.get("delay", 0))
    return Output(total_level(channel, amp), respond, ways, frequencies)


def describe_output(preset, index):
    """Output of a whole preset, with its mixer."""
    amp, channels = preset["amp"], preset["kanaele"]
    inputs = {
        # The EQ of a CVR input is before the mixer, so it can belong to another channel
        number: (level, channels[number]["ein"] if amp == "CVR" else {})
        for number, level in active_inputs(channels[index], amp).items()
    }
    return describe_channel(channels[index], amp, inputs)


def without_crossovers(preset):
    """Preset without high and low passes, to compare them on their own."""

    def strip(side):
        bands = [band for band in side["eq"] if band["typ"] not in ("Hochpass", "Tiefpass")]
        off = {"hp": {**side["hp"], "an": False}, "lp": {**side["lp"], "an": False}}
        return {**side, **off, "eq": bands}

    channels = [{**strip(channel), "ein": strip(channel["ein"])} for channel in preset["kanaele"]]
    return {**preset, "kanaele": channels}
