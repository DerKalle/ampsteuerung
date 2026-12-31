# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Compares program and simulator with packets recorded at a real CVR (records/cvr.json)."""

import json
import pathlib
from unittest import mock

from checks import check, finish
from sample_presets import cvr_settings
from simulators import CvrSimulator

from ampcontrol.formats import cvr
from ampcontrol.protocol.cvr import connection as connection_module
from ampcontrol.protocol.cvr import packets
from ampcontrol.protocol.cvr.packets import Function

RECORDS = pathlib.Path(__file__).parent / "records" / "cvr.json"
IP, PORT = "10.0.0.1", 45455
MESSAGE_HEAD = slice(10, 20)
QUERIES = {
    "identity": packets.build_query(Function.IDENTITY),
    "settings": packets.build_query(Function.ALL_SETTINGS),
    "readings_without_signal": packets.build_query(Function.READINGS),
    "power": packets.build_query(Function.POWER),
    "panel_lock": packets.build_query(Function.PANEL_LOCK),
    "slot_list": packets.build_slot_list_query(),
}
WRITES = {
    "write_trim_-3dB": packets.build_setting("trim", 0, -3),
    "load_slot": packets.build_load_slot(40),
    "save_slot": packets.build_save_slot(5, b"REVIEW Test A"),
    "write_mute_channel_1": packets.build_setting("open", 0, 0),
}


class RecordingSocket:
    """Stands in for the network and keeps what the program sends."""

    def __init__(self):
        self.sent = []

    def sendto(self, packet, _address):
        self.sent.append(packet)


def load_records():
    records = json.loads(RECORDS.read_text(encoding="utf-8"))["records"]
    return {
        name: [(entry["direction"], bytes.fromhex(entry["bytes"])) for entry in entries]
        for name, entries in records.items()
    }


def packets_of(record, direction):
    return [packet for direction_, packet in record if direction_ == direction]


def receive(received):
    """Returns (messages, packets that the program sent back)."""
    with mock.patch.object(connection_module, "_open_socket", lambda _port: RecordingSocket()):
        connection = connection_module.CvrConnection(PORT, PORT)
    messages = [connection._handle_packet(packet, IP, PORT) for packet in received]
    return [message for message in messages if message], connection.socket.sent


def test_program(records):
    answers = {}
    for name, packet in {**QUERIES, **WRITES}.items():
        expected = packets_of(records[name], "send")
        messages, sent_back = receive(packets_of(records[name], "receive"))
        check(f"{name}: sends what the amplifier accepted", [packet, *sent_back] == expected)
        check(f"{name}: number of answers", len(messages) == (name in QUERIES), len(messages))
        if messages:
            answers[name] = packets.parse_message(messages[0]).content
    preset = cvr.read_preset(answers["settings"])
    names = [channel["name"] for channel in preset["kanaele"]]
    check("channel names", names == [f"Kanal {number}" for number in range(1, 5)], names)
    check("40 slots", len(answers["slot_list"]) == 40 * packets.SLOT_NAME_FIELD_SIZE)


def shape(packet):
    """What has to be equal, whatever the settings are: header, size and head of the message."""
    is_first_part = packet[7:8] == b"\1"
    return packet[:10], len(packet), packet[MESSAGE_HEAD] if is_first_part else b""


def test_simulator(records):
    simulator = CvrSimulator(cvr_settings(), loss=0)
    for name, packet in {**QUERIES, **WRITES}.items():
        real = [shape(answer) for answer in packets_of(records[name], "receive")]
        simulated = [shape(answer) for answer in simulator.handle(packet)]
        check(f"{name}: simulator answers like the amplifier", simulated == real, simulated)
    check("nothing forbidden", not simulator.violations, simulator.violations)


def main():
    records = load_records()
    check("every record is used", set(records) == {*QUERIES, *WRITES}, set(records))
    test_program(records)
    test_simulator(records)
    finish()


if __name__ == "__main__":
    main()
