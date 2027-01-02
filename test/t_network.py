# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Strangers in the same WLAN must not block the program or lock out its owner."""

import contextlib
import http.client
import json
import os
import socket
import threading
import time
from pathlib import Path

from checks import check, finish
from program import PORT, get, post, running_program, wait_until

from ampcontrol.server import web

NETWORK_PORT = PORT + 1
STRANGER = "127.0.0.50"
PHONE = "127.0.0.51"
_MANY = 150
_TEST_SILENCE_S = 0.6
_TEST_PAUSE_S = 0.15


def connect(device, port=NETWORK_PORT):
    return socket.create_connection(("127.0.0.1", port), timeout=5, source_address=(device, 0))


def ask(path, request=None, *, device=PHONE, port=NETWORK_PORT, **headers):
    """Returns (status, headers, answer). Sends a command if there is a request."""
    connection = http.client.HTTPConnection("127.0.0.1", port, 20, source_address=(device, 0))
    with contextlib.closing(connection):
        if request is None:
            connection.request("GET", path, headers=headers)
        else:
            body = json.dumps(request)
            connection.request("POST", path, body, {"X-Amp": "1", **headers})
        answer = connection.getresponse()
        return answer.status, answer.headers, answer.read()


def read_all(connection):
    data = b""
    with contextlib.suppress(OSError):  # A reset also ends the connection
        while True:
            chunk = connection.recv(65536)
            if not chunk:
                break
            data += chunk
    return data


def send_raw(head, body=b"", port=NETWORK_PORT):
    with connect(STRANGER, port) as connection:
        with contextlib.suppress(OSError):  # It may be closed before everything is sent
            connection.sendall(head.replace("\n", "\r\n").encode() + b"\r\n\r\n" + body)
        return read_all(connection)


# ---------- Blocking ----------


def is_open(connection):
    connection.settimeout(0.05)
    try:
        return connection.recv(1) != b""
    except socket.timeout:
        return True
    except OSError:
        return False


def test_silent_connections():
    connections = []
    for _ in range(_MANY):
        connections.append(connect(STRANGER))
        connections[-1].sendall(b"POST /anmelden HTTP/1.1\r\n")
    time.sleep(0.5)
    count = sum(is_open(connection) for connection in connections)
    check("one device gets a limited number of connections", 20 <= count <= 40, count)
    check("another device still works", ask("/wer")[0] == 200)
    check("the computer itself, too", get("/wer"))
    for number in range(2, 9):
        device = f"127.0.0.{50 + number}"
        for _ in range(40):
            connections.append(connect(device))
    time.sleep(0.5)
    count = sum(is_open(connection) for connection in connections)
    check("limited in total", count <= 100, count)
    check("the computer itself always works", get("/wer"))
    for connection in connections:
        connection.close()
    check("free again afterwards", wait_until(lambda: ask("/wer")[0] == 200, 5))


def test_several_phones():
    """Behind one address, each with a browser that holds 6 connections."""
    browsers = [
        http.client.HTTPConnection("127.0.0.1", NETWORK_PORT, 5, source_address=(PHONE, 0))
        for _ in range(5 * 6)
    ]
    statuses = set()
    for _ in range(3):
        for browser in browsers:
            browser.request("GET", "/stand")
            answer = browser.getresponse()
            answer.read()
            statuses.add(answer.status)
    for browser in browsers:
        browser.close()
    check("five phones behind one address", statuses == {200}, statuses)


def memory_kb(process):
    status = Path(f"/proc/{process.pid}/status").read_text(encoding="utf-8")
    return int(status.split("VmRSS:")[1].split()[0])


def test_wrong_lengths(program):
    before = memory_kb(program.process)
    send_raw("POST /x HTTP/1.1\nContent-Length: -1", b"x" * 60_000_000)
    after = memory_kb(program.process)
    check("a negative length stores nothing", after - before < 20_000, (before, after))
    for length in ("abc", "-1", "99999999999", "4000001", "1_0"):
        answer = send_raw(
            f"POST /undo HTTP/1.1\nHost: localhost\nX-Amp: 1\nContent-Length: {length}"
        )
        check(f"length {length} gets an answer", b" 403 " in answer[:20], answer[:80])
    nested = b"[" * 100_000
    for body in (nested, b"[]", b"{"):
        head = f"POST /undo HTTP/1.1\nHost: localhost\nX-Amp: 1\nContent-Length: {len(body)}"
        answer = send_raw(head + "\nConnection: close", body)
        check(f"{body[:5]} gets an answer", b" 400 " in answer[:20], answer[:80])
    for head in ("GET //[x HTTP/1.1\nHost: localhost", "GET / HTTP/1.1\nHost: ["):
        answer = send_raw(head + "\nConnection: close")
        check(f"{head[:8]} gets an answer", answer[:10] == b"HTTP/1.1 4", answer[:80])


# ---------- Slow devices ----------


class _SlowApp:
    """Only what RequestHandler needs."""

    def __init__(self):
        self.received = None
        self.commands = self
        self.access = self

    def is_allowed(self, *_, **__):
        return True

    def run(self, _, request):
        self.received = request
        return {"ok": True}


class _ImpatientHandler(web.create_handler(_SlowApp())):
    timeout = _TEST_SILENCE_S
    content = os.urandom(3_000_000)

    def do_GET(self):  # noqa: N802  name required by http.server
        self._answer(self.content, content_type="application/zip")


@contextlib.contextmanager
def impatient_server():
    server = web.http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ImpatientHandler)
    server.daemon_threads = True
    _ImpatientHandler.app.server = server
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def test_slow_devices():
    """Longer than the time limit in total, but never silent for so long."""
    with impatient_server() as port:
        with socket.socket() as phone:
            phone.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 50_000)
            phone.connect(("127.0.0.1", port))
            phone.sendall(b"GET / HTTP/1.1\r\nConnection: close\r\n\r\n")
            received = b""
            while chunk := phone.recv(400_000, socket.MSG_WAITALL):
                received += chunk
                time.sleep(_TEST_PAUSE_S)
        check("a slow download is complete", received.endswith(_ImpatientHandler.content))
        body = json.dumps({"daten": "x" * 100_000}).encode()
        head = f"POST /x HTTP/1.1\r\nHost: localhost\r\nX-Amp: 1\r\nContent-Length: {len(body)}"
        with connect(PHONE, port) as phone:
            phone.sendall(head.encode() + b"\r\n\r\n")
            for start in range(0, len(body), 10_000):
                phone.sendall(body[start : start + 10_000])
                time.sleep(_TEST_PAUSE_S)
            answer = phone.recv(1000)
        received = _ImpatientHandler.app.received
        check("a slow upload, too", received == json.loads(body), answer[:80])
        with connect(STRANGER, port) as silent:
            start = time.time()
            ended = silent.recv(1) == b""
            check("silence ends the connection", ended and time.time() - start < 3)


# ---------- Access ----------


def test_headers():
    for path in ("/", "/setup", "/wer"):
        _, headers, _ = ask(path)
        policy = headers["Content-Security-Policy"] or ""
        is_protected = headers["X-Frame-Options"] == "SAMEORIGIN" and "frame-ancestors" in policy
        check(f"{path}: not in a frame of other web sites", is_protected, headers.items())


def test_password_only_at_the_computer():
    status, _, answer = ask("/passwort", {"neu": "fremd"})
    is_refused = status == 400 and "nur an dem Gerät" in answer.decode()
    check("a guest cannot set a password", is_refused, answer)
    check("the page knows that", json.loads(ask("/zugang")[2])["lokal"] is False)
    check("nobody is locked out", get("/zugang")["frei"] and get("/zugang")["lokal"])
    check("the owner can", post("/passwort", neu="test1234").get("ok"))
    status, headers, _ = ask("/anmelden", {"passwort": "test1234"})
    cookie = (headers["Set-Cookie"] or "").split(";")[0]
    check("a technician logs in", status == 200 and cookie)
    check("and may do everything", ask("/sperre", {"an": False}, Cookie=cookie)[0] == 200)
    check("but not remove it", ask("/passwort", {"neu": ""}, Cookie=cookie)[0] == 400)
    check("without login nothing", ask("/sperre", {"an": False})[0] == 401)
    large = {"daten": "x" * 3_000_000}
    check("a large command gets the answer, too", ask("/bib/einlesen", large)[0] == 401)
    status, _, _ = ask("/anmelden", {"passwort": "x" * 5000})
    check("no endless password", status == 403, status)


def test_log_in_does_not_block():
    """Checking a password takes a while. Who is logged in must not feel that."""
    times = []
    threads = [
        threading.Thread(
            target=ask,
            args=("/anmelden", {"passwort": "falsch"}),
            kwargs={"device": f"127.0.1.{i}"},
        )
        for i in range(1, 25)
    ]
    for thread in threads:
        thread.start()
    while any(thread.is_alive() for thread in threads):
        start = time.time()
        ask("/sperre", {"an": False})
        times.append(time.time() - start)
    times.sort()
    check("others can go on during guesses", times[len(times) // 2] < 0.05, times)


def restart(program):
    program.process.terminate()
    program.wait_for_end()
    program.start()
    wait_until(lambda: get("/wer"))
    post("/netz", an=True)


def test_damaged_password(program):
    path = Path(program.data_folder) / "zugang.json"
    for content in ("", '{"salz": ', "{}", "[]", '{"salz": 1, "hash": 2}'):
        path.write_text(content, encoding="utf-8")
        restart(program)
        is_closed = ask("/sperre", {"an": False})[0] == 401 and ask("/stand")[0] == 401
        check(f"{content or 'empty'}: closed for the network", is_closed)
        access = get("/zugang")
        check("the computer itself works", access["frei"] and access["beschaedigt"], access)
    answer = ask("/anmelden", {"passwort": "test1234"})[2].decode()
    check("a technician learns why", "beschädigt" in answer, answer)
    check("a new password repairs it", post("/passwort", neu="neu12345").get("ok"))
    check("and works", ask("/anmelden", {"passwort": "neu12345"})[0] == 200)
    path.write_text("x", encoding="utf-8")
    restart(program)
    check("it can also be removed", post("/passwort", neu="").get("ok") and not path.exists())
    check("then everything is open", ask("/sperre", {"an": False})[0] == 200)


def test_switching_off():
    """A browser keeps its connection. It must not go on controlling then."""
    browser = http.client.HTTPConnection("127.0.0.1", NETWORK_PORT, 5, source_address=(PHONE, 0))
    with contextlib.closing(browser):
        browser.request("GET", "/stand")
        browser.getresponse().read()
        post("/netz", an=False)
        time.sleep(1)
        try:
            browser.auto_open = 0
            browser.request("GET", "/stand")
            status = browser.getresponse().status
        except (OSError, http.client.HTTPException):
            status = None
    check("no longer shared: known devices are out, too", status is None, status)
    answer = post("/netz", an=True)
    check("and back again", answer.get("ok") and wait_until(lambda: ask("/wer")[0] == 200, 5))
    answer = ask("/netz", {"an": False})[2]
    check("a phone that switches it off gets its answer", json.loads(answer).get("ok"), answer)


def main():
    test_slow_devices()
    with running_program() as program:
        post("/netz", an=True)
        test_silent_connections()
        test_several_phones()
        test_wrong_lengths(program)
        test_headers()
        test_password_only_at_the_computer()
        test_log_in_does_not_block()
        test_damaged_password(program)
        test_switching_off()
    finish()


if __name__ == "__main__":
    main()
