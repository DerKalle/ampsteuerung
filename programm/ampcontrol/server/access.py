# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""One password for all technicians. Without a password everything is open.

Forgotten? Delete the file daten/zugang.json and start again.
"""

import hashlib
import hmac
import json
import secrets
import threading
import time

from ..errors import UserError
from ..storage import write_file
from .paths import DATA, read_json

SESSION_SECONDS = 12 * 3600
_HASH_ROUNDS = 200000
_MIN_LENGTH = 4
_MAX_LENGTH = 64
_WAIT_SECONDS = 1
_LONG_WAIT_SECONDS = 30
_FAILURES_BEFORE_LONG_WAIT = 5


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _HASH_ROUNDS)


class Access:
    _path = DATA / "zugang.json"

    def __init__(self):
        self._lock = threading.Lock()
        self._sessions = {}  # {token: end time}
        self._failures = {}  # {address of the device: (count, blocked until)}
        self._salt, self._hash = self._load()

    def _load(self):
        # A damaged file stops the start on purpose. It must not open the program to everybody.
        try:
            stored = read_json(self._path)
        except FileNotFoundError:
            return None, None
        return bytes.fromhex(stored["salz"]), bytes.fromhex(stored["hash"])

    @property
    def has_password(self):
        return self._hash is not None

    def is_allowed(self, token):
        with self._lock:
            return not self.has_password or self._sessions.get(token, 0) > time.time()

    def _create_session(self):
        now = time.time()
        self._sessions = {token: end for token, end in self._sessions.items() if end > now}
        token = secrets.token_urlsafe(24)
        self._sessions[token] = now + SESSION_SECONDS
        return token

    def _is_correct(self, password):
        return self.has_password and hmac.compare_digest(_hash(password, self._salt), self._hash)

    def log_in(self, password, device=""):
        """Returns the token of the new session. After a wrong password only this device waits."""
        with self._lock:
            count, blocked_until = self._failures.get(device, (0, 0.0))
            remaining = blocked_until - time.time()
            if remaining > 0:
                raise UserError(f"Zu viele Versuche. Bitte {int(remaining + 1)} Sekunden warten.")
            if not self._is_correct(password):
                count += 1
                is_repeated = count % _FAILURES_BEFORE_LONG_WAIT == 0
                wait = _LONG_WAIT_SECONDS if is_repeated else _WAIT_SECONDS
                self._failures[device] = (count, time.time() + wait)
                raise UserError("Das Passwort stimmt nicht")
            self._failures.pop(device, None)
            return self._create_session()

    def log_out(self, token):
        with self._lock:
            self._sessions.pop(token, None)

    def set_password(self, password):
        """An empty password removes it. All other devices have to log in again."""
        if password and not _MIN_LENGTH <= len(password) <= _MAX_LENGTH:
            raise UserError("Passwort: 4 bis 64 Zeichen")
        with self._lock:
            self._sessions = {}
            if not password:
                if self._path.exists():
                    self._path.unlink()
                self._salt = self._hash = None
                return ""
            salt = secrets.token_bytes(16)
            hash_ = _hash(password, salt)
            stored = {"salz": salt.hex(), "hash": hash_.hex()}
            write_file(self._path, json.dumps(stored).encode())
            self._salt, self._hash = salt, hash_
            return self._create_session()
