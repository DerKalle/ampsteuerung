# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Starts the program with simulated amplifiers and talks to it like the page does."""

import contextlib
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

from checks import PROGRAM_FOLDER, check


def _find_free_port(count=1):
    """The first of some free ports in a row. Fixed ones could belong to a program that controls
    real amplifiers, and then all commands of the tests would go to them."""
    while True:
        first = random.randrange(20000, 32000)
        sockets = []
        try:
            for port in range(first, first + count):
                for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
                    sockets.append(socket.socket(socket.AF_INET, kind))
                    sockets[-1].bind(("", port))
            return first
        except OSError:
            continue  # Occupied, try others
        finally:
            for used in sockets:
                used.close()


_FIRST_PORT = _find_free_port(5)
SIMULATOR_PORTS = ",".join(str(_FIRST_PORT + i) for i in range(3))
"""IPD, answers of the CVR, CVR"""
PORT = _FIRST_PORT + 3  # The next one is for the network
URL = f"http://127.0.0.1:{PORT}"

CVR = "CVR 127.0.0.1"
CVR_2 = "CVR 127.0.0.2"
IPD = "IPD 127.0.0.3"
IPD_2 = "IPD 127.0.0.4"
_FIXED_ADDRESSES = [
    *("--cvr", "127.0.0.1", "--cvr", "127.0.0.2"),
    *("--ipd", "127.0.0.3", "--ipd", "127.0.0.4"),
]
_TEST_FOLDER = os.path.dirname(os.path.abspath(__file__))


# ---------- Requests ----------


def get(path):
    with urllib.request.urlopen(URL + path, timeout=5) as answer:
        return json.load(answer)


def post(path, **request):
    data = json.dumps(request).encode()
    prepared = urllib.request.Request(URL + path, data, {"X-Amp": "1"})
    try:
        with urllib.request.urlopen(prepared, timeout=30) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as error:
        return json.load(error)


def address(amp_id):
    """The amplifier as in the requests of the setup page."""
    amp_type, ip = amp_id.split()
    return {"amp": amp_type, "ip": ip}


def run_job(path, amp_id, **request):
    """Start a job at one amplifier and wait for its end."""
    answer = post(path, **address(amp_id), **request)
    if "nr" not in answer:
        return answer
    while True:
        job = get("/auftrag")
        if job["fertig"]:
            return job
        time.sleep(0.05)


# ---------- State ----------


def state():
    return get("/stand")


def amps():
    return state()["amps"]


def amp(amp_id):
    return next(entry for entry in amps() if entry["id"] == amp_id)


def value(amp_id, name):
    """Value in the amplifier, for example "gain/0"."""
    return amp(amp_id)["ist"].get(name)


def values(amp_id, kind):
    """Values of all channels, for example of "mute"."""
    entry = amp(amp_id)
    return [entry["ist"].get(f"{kind}/{channel}") for channel in range(entry["kanaele"])]


def groups():
    return state()["regie"]["gruppen"]


def is_settled():
    """All amplifiers are connected and have everything that was sent."""
    return all(not entry["warten"] and not entry["fehler"] and entry["ist"] for entry in amps())


def wait_until(condition, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        # The program may not answer yet, or the amplifier may not be there yet
        with contextlib.suppress(OSError, KeyError, TypeError, StopIteration):
            if condition():
                return True
        time.sleep(0.1)
    return False


def send(path, **request):
    """Send a command and wait until it has arrived in all amplifiers."""
    answer = post(path, **request)
    wait_until(is_settled)
    return answer


def undo():
    """Press the undo button and agree to its question."""
    step = state()["regie"]["rueckgaengig"]
    return send("/undo", nr=step["nr"], gefragt=step["fragen"])


# ---------- Processes ----------


def start_simulators(log=subprocess.DEVNULL):
    script = os.path.join(_TEST_FOLDER, "start_simulators.py")
    process = subprocess.Popen(
        [sys.executable, script, SIMULATOR_PORTS], stdout=log, stderr=subprocess.STDOUT
    )
    time.sleep(1)
    return process


def start_program(folder, *, data=None, knows_addresses=True, log=subprocess.DEVNULL):
    """data: folder for the data, default: inside the folder of the program"""
    environment = {k: v for k, v in os.environ.items() if k != "AMPSTEUERUNG_DATEN"}
    if data:
        environment["AMPSTEUERUNG_DATEN"] = data
    arguments = ["--port", str(PORT), "--kein-browser", "--test", SIMULATOR_PORTS]
    if knows_addresses:
        arguments += _FIXED_ADDRESSES
    script = os.path.join(folder, "ampsteuerung.py")
    command = [sys.executable, script, *arguments]
    return subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=environment)


class RunningProgram:
    """A copy of the program in a new folder, so that every test starts without data."""

    def __init__(self, temporary_folder):
        self.folder = os.path.join(temporary_folder, "programm")
        ignored = shutil.ignore_patterns("daten", "__pycache__")
        shutil.copytree(PROGRAM_FOLDER, self.folder, ignore=ignored)
        self._log = open(os.path.join(temporary_folder, "log.txt"), "a+")  # noqa: SIM115
        self._simulator_log = open(os.path.join(temporary_folder, "sim.txt"), "w+")  # noqa: SIM115
        self.simulators = start_simulators(self._simulator_log)
        self.process = None
        self.start()

    @property
    def data_folder(self):
        return os.path.join(self.folder, "daten")

    def start(self, *, knows_addresses=True):
        self.process = self.start_another(knows_addresses=knows_addresses)

    def start_another(self, *, knows_addresses=True):
        return start_program(self.folder, knows_addresses=knows_addresses, log=self._log)

    def wait_for_end(self, seconds=15):
        """Returns True if the program ends without a fault."""
        return self.process.wait(seconds) == 0

    def stop(self):
        for process in (self.process, self.simulators):
            process.kill()
            process.wait()
        self._check_simulators()
        self._log.close()
        self._simulator_log.close()

    def _check_simulators(self):
        self._simulator_log.seek(0)
        lines = set(self._simulator_log.read().split("\n")) - {"", "ok"}
        check("nothing forbidden was sent to an amplifier", not lines, lines)

    def print_log(self):
        self._log.seek(0)
        print(self._log.read()[-3000:])


@contextlib.contextmanager
def running_program():
    with tempfile.TemporaryDirectory() as folder:
        program = RunningProgram(folder)
        try:
            connected = wait_until(lambda: len(amps()) == 4 and is_settled(), 25)
            check("all amplifiers are connected", connected)
            if not connected:
                raise RuntimeError("Nothing can be tested without the simulated amplifiers")
            yield program
        except BaseException:
            program.print_log()
            raise
        finally:
            program.stop()
