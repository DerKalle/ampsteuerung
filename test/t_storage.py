# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Files: nothing may get damaged or lost by threads, crashes, a second program or a full disk."""

import contextlib
import json
import os
import resource
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from checks import PROGRAM_FOLDER, check, finish
from program import (
    CVR,
    PORT,
    SIMULATOR_PORTS,
    amps,
    get,
    is_settled,
    post,
    send,
    start_program,
    start_simulators,
    state,
    values,
    wait_until,
)

from ampcontrol import storage
from ampcontrol.protocol import recorder
from ampcontrol.protocol.cvr.observer import ObservedCvr
from ampcontrol.server import data_lock

_WRITES = 150


def test_parallel_writing(folder):
    path = folder / "shared.json"
    contents = [json.dumps([number] * 5000).encode() for number in range(4)]
    storage.write_file(path, contents[0])
    faults = []
    has_ended = threading.Event()

    def write(content):
        try:
            for _ in range(_WRITES):
                storage.write_file(path, content, is_durable=False)
        except OSError as error:
            faults.append(error)

    def read():
        while not has_ended.is_set():
            if path.read_bytes() not in contents:
                faults.append("damaged")

    writers = [threading.Thread(target=write, args=(content,)) for content in contents]
    reader = threading.Thread(target=read)
    for thread in (*writers, reader):
        thread.start()
    for thread in writers:
        thread.join()
    has_ended.set()
    reader.join()
    check("four threads write the same file", not faults, faults[:3])
    check("nothing is left over", os.listdir(folder) == ["shared.json"], os.listdir(folder))


@contextlib.contextmanager
def recorded_syncs():
    """Names of the steps that matter for a power cut, in their order."""
    steps = []
    real_sync, real_replace = os.fsync, os.replace
    os.fsync = lambda file: (steps.append("sync"), real_sync(file))
    os.replace = lambda *paths: (steps.append("replace"), real_replace(*paths))
    try:
        yield steps
    finally:
        os.fsync, os.replace = real_sync, real_replace


def test_power_cut(folder):
    with recorded_syncs() as steps:
        storage.write_json(folder / "a.json", {})
        check("on the disk before it replaces the old file", steps == ["sync", "replace"], steps)
        steps.clear()
        storage.write_json(folder / "b.json", {}, is_durable=False)
        check("a slider does not wait for the disk", steps == ["replace"], steps)
        storage.sync_recent_files()
        storage.sync_recent_files()
        check("but the disk gets it a moment later, once", steps == ["replace", "sync"], steps)


def test_failed_writing(folder):
    storage.write_file(folder / "a.json", b"old")
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (10, hard))
    try:
        faults = storage.try_all(lambda: storage.write_file(folder / "a.json", b"x" * 100))
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
    is_old = (folder / "a.json").read_bytes() == b"old"
    check("a failed write keeps the old file", faults and is_old, faults)
    check("and leaves nothing behind", os.listdir(folder) == ["a.json"], os.listdir(folder))


def test_old_versions(folder):
    path = folder / "a.json"
    for content in (b"1", b"2", b"3"):
        storage.write_file(path, content)
        storage.keep_old_version(path)
    storage.hide_file(path)
    kept = sorted(other.read_bytes() for other in folder.glob("*.alt"))
    check("every older version is kept", kept == [b"1", b"2", b"3", b"3"], kept)


def test_leftovers(folder):
    for name in ("a.json.0123abcd.neu", "Box.neu", "a.json"):
        (folder / name).write_bytes(b"x")
    storage.remove_leftovers(folder)
    names = sorted(os.listdir(folder))
    check("only own temporary files are removed", names == ["Box.neu", "a.json"], names)


class _Controller:
    """Only what the recorder needs."""

    def __init__(self):
        self.lines = []
        self.log = self.lines.append

    def write_files(self):
        """Nothing to do."""


def test_recorder(folder):
    """A file that cannot be created must not end the recording for good."""
    controller = _Controller()
    stop_event = threading.Event()
    readings = folder / "readings"  # Does not exist yet, so that the first attempts fail
    arguments = (lambda: [ObservedCvr("127.0.0.1")], controller, str(readings), stop_event)
    thread = threading.Thread(target=recorder.record, args=arguments)
    thread.start()
    check("a fault is reported", wait_until(lambda: controller.lines, 5))
    readings.mkdir()
    check("and the recording starts later", wait_until(lambda: os.listdir(readings), 5))
    stop_event.set()
    thread.join()
    check("one report is enough", len(controller.lines) == 1, controller.lines)


# ---------- The whole program ----------


def end(process):
    process.send_signal(signal.SIGTERM)
    return process.wait(20)


def test_second_program(data):
    """Another port, but the same data."""
    first = start_program(PROGRAM_FOLDER, data=data)
    check("starts", wait_until(lambda: get("/wer")))
    script = os.path.join(PROGRAM_FOLDER, "ampsteuerung.py")
    page = Path(data) / "shown.txt"
    browser = Path(data) / "browser.sh"
    browser.write_text(f'#!/bin/sh\necho "$1" > "{page}"\n', encoding="utf-8")
    browser.chmod(0o700)
    second = subprocess.run(
        [sys.executable, script, "--port", str(PORT + 50), "--test", SIMULATOR_PORTS],
        env={**os.environ, "AMPSTEUERUNG_DATEN": data, "BROWSER": f"{browser} %s"},
        stderr=subprocess.PIPE,
        timeout=40,
        check=False,
    )
    text = second.stderr.decode()
    check("a second program with the same data ends", second.returncode == 1, second)
    check("and says why", "läuft schon mit denselben Daten" in text, text)
    check("also in the browser", wait_until(page.exists, 5))
    shown = Path(page.read_text(encoding="utf-8").strip()[len("file://") :])
    check("as a page", "denselben Daten" in shown.read_text(encoding="utf-8"), shown)
    shown.unlink()
    check("the first one goes on", get("/wer"))
    check("and ends", end(first) == 0)


def test_restart_at_once(data):
    """The old program still holds the data for a moment."""
    os.mkdir(os.path.join(data, "daten"))
    lock = data_lock.claim(Path(data) / "daten")
    program = start_program(PROGRAM_FOLDER, data=data)
    time.sleep(1.5)
    check("waits for the old one", program.poll() is None)
    lock.close()
    check("and starts then", wait_until(lambda: get("/wer")))
    end(program)


def fill_disk(process):
    """From now on every write fails, like on a full disk."""
    _, hard = resource.prlimit(process.pid, resource.RLIMIT_FSIZE)
    resource.prlimit(process.pid, resource.RLIMIT_FSIZE, (0, hard))


def test_full_disk(data):
    simulators = start_simulators()
    program = start_program(PROGRAM_FOLDER, data=data)
    try:
        check("connected", wait_until(lambda: len(amps()) == 4 and is_settled(), 25))
        fill_disk(program)
        group = next(iter(state()["regie"]["gruppen"]))
        send("/gruppe/eq", gruppe=group, band=0, hz=250, db=-6, q=2)
        post("/alles/stumm", an=True)
        check("muting works", wait_until(lambda: all(values(CVR, "mute"))), values(CVR, "mute"))
        answer = post("/ende")
        check("the end reports the fault", answer.get("nicht_gespeichert"), answer)
        check("and comes in spite of it", program.wait(15) == 0)
    finally:
        program.kill()
        simulators.kill()


def test_private_password(data):
    path = Path(data) / "daten" / "zugang.json"
    program = start_program(PROGRAM_FOLDER, data=data)
    wait_until(lambda: get("/wer"))
    post("/passwort", neu="test1234")
    mode = stat.S_IMODE(path.stat().st_mode)
    check("other users cannot read the password file", mode == 0o600, oct(mode))
    end(program)
    path.chmod(0o644)
    program = start_program(PROGRAM_FOLDER, data=data)
    wait_until(lambda: get("/wer"))
    mode = stat.S_IMODE(path.stat().st_mode)
    check("also one of an older version", mode == 0o600, oct(mode))
    end(program)


def main():
    for test in (
        test_parallel_writing,
        test_power_cut,
        test_failed_writing,
        test_old_versions,
        test_leftovers,
        test_recorder,
    ):
        with tempfile.TemporaryDirectory() as folder:
            test(Path(folder))
    for test in (test_second_program, test_restart_at_once, test_full_disk, test_private_password):
        with tempfile.TemporaryDirectory() as folder:
            test(folder)
    finish()


if __name__ == "__main__":
    main()
