# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Sending presets: questions before open outputs get louder, and names of preset slots."""

import copy

from checks import check, finish
from program import (
    CVR,
    IPD,
    amp,
    is_settled,
    post,
    run_job,
    running_program,
    send,
    values,
    wait_until,
)

PREFIX = "LAUTER|"


def read_preset(amp_id):
    return run_job("/amp/lesen", amp_id)["ergebnis"]["preset"]


def transfer(amp_id, preset, mute="vorher", **request):
    job = run_job("/amp/senden", amp_id, preset=preset, mute=mute, **request)
    wait_until(is_settled)
    return job


def risks_of(job):
    error = job.get("fehler", "")
    return error[len(PREFIX) :].split("\n") if error.startswith(PREFIX) else []


def open_outputs(amp_id):
    for channel in range(amp(amp_id)["kanaele"]):
        send("/setzen", amp=amp_id, p=f"mute/{channel}", wert=0)


def prepare(amp_id):
    """A preset with crossovers in an amplifier with open outputs."""
    preset = read_preset(amp_id)
    for channel in preset["kanaele"]:
        for side in (channel, channel["ein"]):
            side["hp"]["an"] = side["lp"]["an"] = False
            for band in side["eq"]:
                band["an"] = False
        channel["hp"].update(an=True, hz=95)
        channel["lp"].update(an=True, hz=2000)
    check(f"{amp_id}: muted without a question", "fehler" not in transfer(amp_id, preset, "stumm"))
    return preset


def changed(preset, change):
    """change(channel) is called with the first channel."""
    result = copy.deepcopy(preset)
    change(result["kanaele"][0])
    return result


def check_refused(amp_id, name, preset, expected):
    before = read_preset(amp_id)["kanaele"]
    job = transfer(amp_id, preset)
    check(f"{amp_id}: {name} asks", risks_of(job) == expected, job)
    is_unchanged = read_preset(amp_id)["kanaele"] == before
    check(f"{amp_id}: and changes nothing", is_unchanged and not any(values(amp_id, "mute")))


def boost(channel):
    channel["eq"][0].update(an=True, typ="Glocke", hz=1000, db=9, q=1)


def test_questions(amp_id, label):
    preset = prepare(amp_id)
    open_outputs(amp_id)
    check(f"{amp_id}: the same again does not ask", not transfer(amp_id, preset).get("fehler"))
    a_bit_louder = changed(preset, lambda channel: channel.update(gain=channel["gain"] + 5))
    check(f"{amp_id}: 5 dB do not ask", not transfer(amp_id, a_bit_louder).get("fehler"))
    transfer(amp_id, preset)
    much_louder = changed(preset, lambda channel: channel.update(gain=channel["gain"] + 8))
    check_refused(amp_id, "8 dB", much_louder, [f"Kanal {label}: wird 8 dB lauter"])
    text = f"Kanal {label}: wird 9 dB lauter (bei 1,0 kHz)"
    check_refused(amp_id, "an EQ band", changed(preset, boost), [text])
    no_high_pass = changed(preset, lambda channel: channel["hp"].update(an=False))
    text = f"Kanal {label}: Hochpass 95 Hz fällt weg"
    check_refused(amp_id, "no high pass", no_high_pass, [text])
    lower = changed(preset, lambda channel: channel["hp"].update(hz=70))
    text = f"Kanal {label}: Hochpass nur noch 70 Hz statt 95 Hz"
    check_refused(amp_id, "a lower high pass", lower, [text])
    no_low_pass = changed(preset, lambda channel: channel["lp"].update(an=False))
    text = f"Kanal {label}: Tiefpass 2,0 kHz fällt weg"
    check_refused(amp_id, "no low pass", no_low_pass, [text])
    test_agreement(amp_id, much_louder, no_high_pass)


def test_agreement(amp_id, much_louder, no_high_pass):
    risks = risks_of(transfer(amp_id, much_louder))
    check(f"{amp_id}: other risks ask again", risks_of(transfer(amp_id, no_high_pass, ja=risks)))
    job = transfer(amp_id, much_louder, ja=risks)
    check(f"{amp_id}: sent after the confirmation", not job.get("fehler"), job)
    check(f"{amp_id}: open as before", not any(values(amp_id, "mute")), values(amp_id, "mute"))


def test_muted_channel(preset):
    """A muted output cannot get louder, but it can if the preset opens it."""
    send("/setzen", amp=CVR, p="mute/0", wert=1)
    louder = changed(preset, lambda channel: channel.update(trim=channel["trim"] + 9))
    louder["kanaele"][0]["offen"] = True
    check("opened by the preset asks", risks_of(transfer(CVR, louder, "preset")))
    job = transfer(CVR, louder)
    check("a muted output does not ask", not job.get("fehler"), job)
    check("and stays muted", values(CVR, "mute") == [1, 0, 0, 0], values(CVR, "mute"))


def test_empty_preset(amp_id):
    open_outputs(amp_id)
    preset = post("/neu", amp=amp_id.split()[0])["preset"]
    risks = risks_of(transfer(amp_id, preset))
    check(f"{amp_id}: empty preset asks", risks and "leer" in risks[0], risks)
    job = transfer(amp_id, preset, "stumm")
    check(f"{amp_id}: but not if it stays muted", not job.get("fehler"), job)
    transfer(amp_id, preset, "vorher")


def save(preset, name, slot=12, replaced=None):
    request = {"preset": preset, "platz": slot, "name": name, "ueberschreiben": replaced}
    return run_job("/amp/speichern", CVR, **request)


def test_slot_names(preset):
    for name in ("Test \U0001f600", "leer", "", "x" * 25):
        job = save(preset, name)
        check(f"slot name {name!r} refused", "Name:" in job.get("fehler", ""), job)
    names = run_job("/amp/namen", CVR)["ergebnis"]["namen"]
    check("and nothing was saved", not names[11], names)
    replaced = None
    for name in ("Bühne links", "Größe"):
        job = save(preset, name, replaced=replaced)
        check(f"slot name {name} saved", not job.get("fehler"), job)
        names = run_job("/amp/namen", CVR)["ergebnis"]["namen"]
        check("and read back", names[11] == name, names[11])
        replaced = name


def main():
    with running_program():
        test_questions(CVR, "1")
        test_questions(IPD, "A")
        test_muted_channel(read_preset(CVR))
        test_slot_names(read_preset(CVR))
        test_empty_preset(CVR)
        test_empty_preset(IPD)
    finish()


if __name__ == "__main__":
    main()
