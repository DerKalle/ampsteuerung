# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Finds the CVRs in the network."""

import contextlib
import socket
import time

from ...errors import UserError
from .packets import Function, build_query, parse_message
from .readings import decode_identity

_ROUNDS = 3  # UDP packets can get lost
_ANSWER_WAIT_S = 1.2
_PAUSE_BETWEEN_ADDRESSES_S = 0.002
_LINK_LOCAL = "169.254."


def _own_addresses():
    try:
        addresses = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []  # The computer does not know its own name
    return [ip for ip in addresses if not ip.startswith("127.")]


def _network_of(ip):
    return ip.rsplit(".", 1)[0]


def _broadcast_addresses():
    """Windows sends 255.255.255.255 to one network only, so ask every own network."""
    networks = [_network_of(ip) + ".255" for ip in _own_addresses()]
    return list(dict.fromkeys(["255.255.255.255", _LINK_LOCAL + "255.255", *networks]))


def _collect_names(connection, end):
    """{ip: name or None} of all amplifiers that answer until this time."""
    found = {}
    for ip, data in connection.receive(end):
        try:
            message = parse_message(data)
        except ValueError:
            continue  # Damaged on the way
        if message.function == Function.IDENTITY:
            found[ip] = decode_identity(message.content)
    return found


def _ask_all(connection, addresses):
    """One network without connection must not stop the search in the others."""
    fault = None
    was_sent = False
    for address in addresses:
        try:
            connection.send(address, build_query(Function.IDENTITY))
            was_sent = True
        except UserError as error:
            fault = error
    if not was_sent:
        raise fault


def search(connection, seconds):
    """Ask all networks with broadcasts. Returns {ip: name or None}."""
    found = {}
    for _ in range(_ROUNDS):
        _ask_all(connection, _broadcast_addresses())
        found.update(_collect_names(connection, time.time() + seconds / _ROUNDS))
    return found


def search_each_address(connection, networks=None):
    """For networks that block broadcasts: ask all 254 addresses, about 2 s for each network."""
    if networks is None:
        own = [ip for ip in _own_addresses() if not ip.startswith(_LINK_LOCAL)]
        networks = dict.fromkeys(map(_network_of, own))
    found = {}
    for network in networks:
        position = connection.current_position()
        for number in range(1, 255):
            with contextlib.suppress(UserError):  # Not reachable means not there
                connection.send(f"{network}.{number}", build_query(Function.IDENTITY))
            time.sleep(_PAUSE_BETWEEN_ADDRESSES_S)
        connection.go_back_to(position)
        found.update(_collect_names(connection, time.time() + _ANSWER_WAIT_S))
    return found
