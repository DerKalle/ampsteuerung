# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Answers of the CVR in several UDP packets: a lost part must not block later answers."""

import socket
import struct
import time

from checks import check, finish

from ampcontrol.protocol.cvr.connection import CvrConnection

_MAGIC = 0xD903
_MODEL = 0x194


def build_message(function, content):
    message = bytes([0x55, function, 1, 0, 0, 0, 0, 0, 0, 0]) + content
    message += struct.pack(">H", len(message) + 3)
    return message + bytes([sum(message) & 0xFF])


def build_part(count, number, content):
    return struct.pack("<HhBhBBB", _MAGIC, _MODEL, count, len(content), number, 0, 0) + content


LONG = build_message(0x1B, bytes(range(256)) * 8)
SHORT = build_message(0x06, bytes(92))
CONTENTS = (LONG[:700], LONG[700:1400], LONG[1400:])
PARTS = [build_part(3, number, content) for number, content in enumerate(CONTENTS, 1)]
SINGLE = build_part(1, 1, SHORT)


def main():
    connection = CvrConnection(0, 9)
    target = ("127.0.0.1", connection.socket.getsockname()[1])
    amp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    amp.bind(("127.0.0.1", 0))

    def send(*parts):
        for part in parts:
            amp.sendto(part, target)
        return [message for _, message in connection.receive(time.time() + 0.3)]

    first, second, third = PARTS
    check("several parts", send(first, second, third) == [LONG])
    received = send(first, second, SINGLE, SINGLE)
    check("later answers arrive after a lost part", received == [SHORT, SHORT], len(received))
    check("repeated part", send(first, first, second, third) == [LONG])
    check("other order", send(second, first, third) == [LONG])
    changed = build_part(3, 2, CONTENTS[1][:-1] + b"x")
    received = send(first, changed, first, second, third)
    check("new message after the last part was lost", received == [LONG], len(received))
    send(first)
    time.sleep(1.1)
    check("old parts expire", send(second, third, SINGLE) == [SHORT])
    connection.close()
    amp.close()
    finish()


if __name__ == "__main__":
    main()
