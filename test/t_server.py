# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""The whole program without a browser: groups, jobs, live connection, restart, missing amps."""

import contextlib
import json
import os
import threading
import time
import urllib.error
import urllib.request

from checks import check, finish
from program import (
    CVR,
    CVR_2,
    IPD,
    IPD_2,
    URL,
    address,
    amp,
    amps,
    get,
    groups,
    is_settled,
    post,
    run_job,
    running_program,
    send,
    state,
    undo,
    value,
    values,
    wait_until,
)

ALL = "Alle"
"""Name of the group with all channels that exists at the first start."""


# ---------- Groups ----------


def test_overview():
    wanted = ["CVR Rack links", "CVR Rack rechts", "IPD Delay", "IPD Monitore"]
    are_known = wait_until(lambda: [entry["name"] for entry in amps()] == wanted)
    check("names", are_known, [entry["name"] for entry in amps()])
    check("every channel is in the first group", len(groups()[ALL]["kanaele"]) == 12)


def gains_are(amp_id, wanted):
    current = values(amp_id, "gain")
    return all(abs(gain - other) < 0.01 for gain, other in zip(current, wanted))


def test_group_levels():
    start = values(CVR, "gain")
    is_sub = amp(CVR)["sub"]

    def expected(*, tops, subs):
        return [gain + (subs if sub else tops) for gain, sub in zip(start, is_sub)]

    send("/gruppe/gain", gruppe=ALL, wert=-3)
    check("level of a group", gains_are(CVR, expected(tops=-3, subs=-3)), values(CVR, "gain"))
    send("/gruppe/balance", gruppe=ALL, wert=-4)
    subs_lowered = expected(tops=-3, subs=-7)
    check("balance -4: only subs", gains_are(CVR, subs_lowered), values(CVR, "gain"))
    time.sleep(1.6)  # Fast changes of the same value are one step for undo
    send("/gruppe/balance", gruppe=ALL, wert=5)
    tops_lowered = expected(tops=-8, subs=-3)
    check("balance +5: only tops", gains_are(CVR, tops_lowered), values(CVR, "gain"))
    undo()
    is_undone = wait_until(lambda: gains_are(CVR, subs_lowered) and is_settled())
    check("undo", is_undone and groups()[ALL]["balance"] == -4)
    send("/gruppe/balance", gruppe=ALL, wert=0)
    send("/gruppe/gain", gruppe=ALL, wert=0)
    check("back at the start", gains_are(CVR, start), values(CVR, "gain"))


def set_mute(amp_id, channel, is_muted):
    send("/setzen", amp=amp_id, p=f"mute/{channel}", wert=int(is_muted))


def are_all_muted():
    return all(all(values(entry["id"], "mute")) for entry in amps())


def test_mute_all():
    set_mute(CVR, 3, True)
    post("/alles/stumm", an=True)
    check("all muted", wait_until(lambda: is_settled() and are_all_muted()))
    send("/alles/stumm", an=False)
    check("what was muted before stays muted", values(CVR, "mute") == [0, 0, 0, 1])
    set_mute(CVR, 3, False)
    send("/alles/stumm", an=True)
    undo()
    is_undone = not state()["regie"]["alles_stumm"] and value(CVR, "mute/0") == 0
    check("undo takes it back completely", is_undone)
    send("/alles/stumm", an=True)
    set_mute(CVR, 0, False)
    set_mute(CVR, 0, True)
    send("/alles/stumm", an=False)
    check("muted by hand meanwhile stays muted", values(CVR, "mute") == [1, 0, 0, 0])
    set_mute(CVR, 0, False)


def test_group_eq():
    send("/gruppe/eq", gruppe=ALL, band=0, hz=250, db=-6, q=2)
    check("EQ of a group", value(CVR_2, "eqdb/0/0") == -6, amp(CVR_2)["ist"])


# ---------- Jobs of the setup ----------

_LONGEST_GAP_MS = 2500 if os.environ.get("CI") else 900
"""The shared computers of GitHub stall for a second now and then. After 3 s an amplifier counts
as missing."""


@contextlib.contextmanager
def longest_gap(amp_id):
    """Measures how old the readings of this amplifier get meanwhile, in ms."""
    end = threading.Event()
    gaps = [0]

    def watch():
        while not end.is_set():
            gaps.append(amp(amp_id)["alter_ms"] or 0)
            time.sleep(0.03)

    thread = threading.Thread(target=watch)
    thread.start()
    yield lambda: max(gaps)
    end.set()
    thread.join()


def read_preset(amp_id):
    job = run_job("/amp/lesen", amp_id)
    preset = job.get("ergebnis", {}).get("preset", {})
    check(f"{amp_id}: read", preset.get("amp") == address(amp_id)["amp"], job)
    return preset


def test_reading():
    for amp_id, slot_count in ((CVR, 40), (IPD, 100)):
        read_preset(amp_id)
        check(f"{amp_id}: observed again", wait_until(is_settled))
        job = run_job("/amp/namen", amp_id)
        names = job.get("ergebnis", {}).get("namen", [])
        check(f"{amp_id}: names of all slots", len(names) == slot_count, job)
    wait_until(is_settled)
    has_group_eq = not any(entry["eq_neu"] for entry in amps()) and value(IPD, "eqdb/0/0") == -6
    check("reading does not touch the EQ of the group", has_group_eq, amp(IPD))


def test_sending(amp_id):
    preset = read_preset(amp_id)
    preset["kanaele"][0]["delay"] = 2
    job = run_job("/amp/senden", amp_id, preset=preset, mute="stumm")
    was_sent = not job.get("fehler") and job["ergebnis"]["geschrieben"] > 0
    check(f"{amp_id}: preset sent", was_sent, job)
    shows_name = wait_until(lambda: "vom PC" in amp(amp_id)["preset"])
    check(f"{amp_id}: shows its name", shows_name, amp(amp_id)["preset"])
    wait_until(is_settled)
    check(f"{amp_id}: muted afterwards", all(values(amp_id, "mute")), values(amp_id, "mute"))
    time.sleep(2)
    check(f"{amp_id}: and stays muted", all(values(amp_id, "mute")), values(amp_id, "mute"))
    return preset


def test_power(amp_id):
    job = run_job("/amp/strom", amp_id, an=False)
    check(f"{amp_id}: standby", wait_until(lambda: amp(amp_id)["standby"]), job)
    job = run_job("/amp/strom", amp_id, an=True)
    is_on = wait_until(lambda: not amp(amp_id)["standby"] and value(amp_id, "mute/0") == 1)
    check(f"{amp_id}: on and muted as before", is_on, (job, amp(amp_id)))
    time.sleep(3)
    check(f"{amp_id}: does not open by itself", all(values(amp_id, "mute")))


def test_jobs():
    with longest_gap(CVR_2) as gap:
        test_reading()
        preset = test_sending(CVR)
        test_sending(IPD)
        job = run_job("/amp/speichern", CVR, preset=preset, platz=7, name="Neu7")
        check("slot saved", not job.get("fehler"), job)
        test_power(CVR)
        test_power(IPD)
        job = run_job("/amp/geraet", IPD_2, name="Moni 2")
        check("new name", wait_until(lambda: amp(IPD_2)["name"] == "Moni 2"), job)
        job = run_job("/amp/sichern", CVR)
        check("whole amplifier backed up", not job.get("fehler"), job)
        check("the other CVR was observed all the time", gap() < _LONGEST_GAP_MS, gap())


def test_live_connection():
    answer = post("/live/start", ip="127.0.0.2")
    preset = answer.get("doc")
    check("live connection", preset, answer)
    band = {"an": True, "typ": "Glocke", "hz": 1000, "db": -3, "q": 1}
    preset["kanaele"][1]["eq"][0].update(band)
    written = post("/live/setzen", preset=preset, nr=answer["nr"])
    check("change arrives", written.get("nr"), written)
    check("still observed", amp(CVR_2)["alter_ms"] < 500)
    job = run_job("/amp/lesen", CVR_2)
    check("no job at this amplifier meanwhile", "live" in job.get("fehler", ""), job)
    job = run_job("/amp/lesen", CVR)
    check("but at another one", not job.get("fehler"), job)
    post("/live/ende")


# ---------- Groups and addresses by hand ----------


def test_rename_group():
    send("/gruppe/gain", gruppe=ALL, wert=-2)
    before = values(CVR, "gain")
    answer = post("/gruppe/name", gruppe=ALL, neu=" Saal ")
    renamed = groups()
    is_kept = list(renamed) == ["Saal"] and renamed["Saal"]["gain"] == -2
    check("group renamed, level stays", is_kept and answer.get("ok"), renamed)
    time.sleep(1)
    check("nothing changes at the amplifiers", values(CVR, "gain") == before)
    for name in ("Saal", "", "a<b", "x" * 25):
        check(f"refused: {name[:5]!r}", "fehler" in post("/gruppe/name", gruppe="Saal", neu=name))
    post("/undo")
    check("undo gives the old name back", list(groups()) == [ALL], list(groups()))
    send("/gruppe/gain", gruppe=ALL, wert=0)


def test_wrong_addresses():
    for ip in ("abc", "192.168.1.999", "255.255.255.255", "192.168.1.255", "224.0.0.1"):
        answer = post("/anlage/ip", amp="CVR", ip=ip)
        check(f"address {ip}", "IP-Adresse" in answer.get("fehler", ""), answer)
    check("none of them was added", len(amps()) == 4, len(amps()))


def post_mute_sent_at(sent_ms):
    """Returns the answer to a mute with this time in its header."""
    data = json.dumps({"amp": CVR_2, "p": "mute/2", "wert": 1}).encode()
    headers = {"X-Amp": "1", "X-Amp-Zeit": str(sent_ms)}
    try:
        request = urllib.request.Request(URL + "/setzen", data, headers)
        with urllib.request.urlopen(request) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        return json.load(error)


def test_late_command():
    """After a hang the old commands arrive all at once."""
    before = value(CVR_2, "mute/2")
    answer = post_mute_sent_at(state()["zeit"] - 5000)
    time.sleep(1)
    is_refused = "zu spät" in answer.get("fehler", "") and value(CVR_2, "mute/2") == before
    check("a command from 5 s ago is refused", is_refused, answer)
    answer = post_mute_sent_at(state()["zeit"])
    check("a new one works", wait_until(lambda: value(CVR_2, "mute/2") == 1), answer)
    send("/setzen", amp=CVR_2, p="mute/2", wert=before)


# ---------- Files, access, end ----------


def test_boxes():
    """The IPD version of a box is calculated, unless it would have to be muted."""

    def save_and_load(type_):
        channel = post("/neu", amp="CVR")["preset"]["kanaele"][0]
        channel["hp"] = {"an": True, "typ": type_, "hz": 80.0}
        saved = post("/bib/box", name="Testbox", amp="CVR", daten=channel, ersetzen=True)
        loaded = post("/bib/laden", pfad="Boxen/Testbox.json", fuer="IPD")
        return saved["hinweis"], sorted(loaded["fassungen"])

    note, versions = save_and_load("LR24")
    check("box with IPD version", versions == ["CVR", "IPD"] and "neu berechnet" in note, note)
    note, versions = save_and_load("LR48")
    check("none with less protection", versions == ["CVR"] and "schützt weniger" in note, note)


def test_refused_requests(program):
    check("a present amplifier stays", "da" in post("/anlage/weg", amp=CVR_2).get("fehler", ""))
    check("no other values", post("/setzen", amp=CVR_2, p="eqdb/0/0", wert=1).get("fehler"))
    try:
        with urllib.request.urlopen(URL + "/datei/..%2Fdaten%2Fanlage.json") as answer:
            status = answer.status
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
    check("no files outside the folder", status == 404, status)
    check("the file is there", os.path.exists(os.path.join(program.data_folder, "anlage.json")))
    for host, is_accepted in (("evil.example:80", False), ("192.168.1.5:8770", True)):
        request = urllib.request.Request(
            URL + "/undo", b"{}", {"X-Amp": "1", "Host": host}, method="POST"
        )
        try:
            urllib.request.urlopen(request).close()
            status = 200
        except urllib.error.HTTPError as error:
            status = error.code
            error.close()
        check(f"page opened as {host}", (status != 403) == is_accepted, status)


def test_history():
    time.sleep(6)
    points = get("/verlauf?amp=CVR%20127.0.0.2")["punkte"]
    check("history for the charts", len(points) > 5 and points[-1]["dauer"], points[-1:])


def test_restart(program):
    second = program.start_another()
    check("a second start ends at once", second.wait(8) == 0)
    post("/passwort", neu="test1234")
    refused = "fehler" in post("/setzen", amp=CVR_2, p="mute/0", wert=1)
    check("refused without the password", refused)
    check("a wrong password is refused", "fehler" in post("/anmelden", passwort="falsch"))
    time.sleep(1.2)
    check("the right one works", post("/anmelden", passwort="test1234").get("ok"))
    os.remove(os.path.join(program.data_folder, "zugang.json"))
    program.process.terminate()
    check("ended from outside", program.wait_for_end())
    program.start(knows_addresses=False)
    knows_amps = wait_until(lambda: len(amps()) == 4 and is_settled(), 25)
    check("remembers the amplifiers", knows_amps)


def test_end_with_reset(program):
    start = value(CVR_2, "gain/0")
    send("/gruppe/gain", gruppe=ALL, wert=-5)
    check("lowered", value(CVR_2, "gain/0") == start - 5)
    answer = post("/ende", zurueck=True)
    check("end", answer.get("ok") and not answer["offen"] and program.wait_for_end(), answer)
    program.start(knows_addresses=False)
    wait_until(lambda: is_settled() and len(amps()) == 4, 25)
    check("everything as before", value(CVR_2, "gain/0") == start, value(CVR_2, "gain/0"))


def test_end_during_a_job(program):
    """Saving opens the outputs for a moment, so the program must not end in the middle."""
    preset = run_job("/amp/lesen", IPD)["ergebnis"]["preset"]
    post("/amp/speichern", **address(IPD), preset=preset, platz=20, name="Ende", mute="stumm")
    answer = post("/ende")
    check("the program ends", answer.get("ok") and program.wait_for_end(), answer)
    program.start(knows_addresses=False)
    wait_until(lambda: is_settled() and len(amps()) == 4, 25)
    names = run_job("/amp/namen", IPD)["ergebnis"]["namen"]
    check("the slot is saved", names[19] == "Ende", names[:25])
    check("and the outputs are muted", values(IPD, "mute") == [1, 1], values(IPD, "mute"))


def test_missing_amps(program):
    program.simulators.kill()
    program.simulators.wait()
    are_reported = wait_until(lambda: all(entry["fehler"] for entry in amps()), 25)
    check("missing amplifiers are reported", are_reported, amps())
    time.sleep(6)
    names = [entry["name"] for entry in amps()]
    check("they keep their names", names[0] == "CVR Rack links", names)
    answer = post("/anlage/weg", amp=CVR_2)
    check("a missing one can be removed", answer.get("ok") and len(amps()) == 3, answer)
    post("/ende")
    check("the program ends in spite of them", program.wait_for_end(20))
    files = os.listdir(program.data_folder)
    check("the readings were recorded", any(name.startswith("messwerte") for name in files), files)


def main():
    with running_program() as program:
        test_overview()
        test_group_levels()
        test_mute_all()
        test_rename_group()
        test_wrong_addresses()
        test_late_command()
        test_group_eq()
        test_jobs()
        test_live_connection()
        test_boxes()
        test_refused_requests(program)
        test_history()
        test_restart(program)
        test_end_with_reset(program)
        test_end_during_a_job(program)
        test_missing_amps(program)
    finish()


if __name__ == "__main__":
    main()
