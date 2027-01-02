# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Jobs of the setup page at one IPD."""

import contextlib
import struct
import time

from ...errors import UserError
from ...formats import ipd
from ...formats.ipd_addresses import (
    CHANNELS,
    LINKS,
    PRESET_ADDRESSES,
    PRESET_NAME,
    TEXT_SIZE,
    Block,
)
from ..backups import store_preset
from ..device import (
    FAULTS,
    Device,
    check_saved,
    check_slot_is_free,
    encode_device_name,
    ignore_report,
)
from ..environment import environment
from ..transfer_risks import find_risks, require_agreement
from .addresses import (
    BUTTONS,
    DEVICE_NAME,
    LOAD_SLOT,
    MUTED,
    OUTPUT_MUTES,
    POWER_ON,
    PRESSED,
    RELEASED,
    RIGHTS,
    SAVE_SLOT,
    SLOT_NUMBER,
    SLOTS,
    STANDBY,
    STATUS,
    decode_text,
    is_standby,
    slot_name,
)
from .frames import write_packet
from .link import IpdLink
from .loudness import largest_increase

_PACKET_PAUSE_S = 0.01
_ADDRESSES_PER_READ = 40
_READ_ROUNDS = 20  # The IPD often needs 4 to 7 rounds (measured by REVIEW)
_MAX_WRITE_ROUNDS = 6
_ATTEMPTS = 8
_SAVING_MUTES_STEPS = 12
_POWER_ON_STEPS = 7
"""Together with the waiting before about 11 s. The IPD does not take mutes reliably in the first
7 s after power-on (measured)."""
_LOADING_STEPS = 3
_REPORT_INTERVAL = 10
_MANY_VALUES = 40

_MAY_CHANGE = 2
_MAY_SAVE = 8
_EMPTY_SLOT = "Empty"
_EMPTY_SLOT_LOADED = "Factory Default"

_ALL_MUTED = dict.fromkeys(OUTPUT_MUTES, MUTED)
_UNLINKED = dict.fromkeys(LINKS, b"\0")
_MAYBE_OPEN = "ACHTUNG: Ausgänge können offen sein!"
_BUSY_HINT = "IntelliDrive und Amp Live geschlossen? Die IPD nimmt nur eine Verbindung an."


def _find_differences(current, wanted):
    return [address for address, value in wanted.items() if current[address] != value]


def _encode_slot(slot):
    return struct.pack(">L", slot)


def _encode_mutes(opened):
    return {address: bytes([int(not is_open)]) for address, is_open in zip(OUTPUT_MUTES, opened)}


def _is_empty(preset):
    """Nobody has set anything yet, apart from names and mutes."""

    def settings(preset):
        values = ipd.encode_preset(ipd.without_link(preset)).items()
        ignored = (Block.NAME, Block.MUTE)
        return {address: value for address, value in values if address[0] not in ignored}

    return settings(preset) == settings(ipd.neutral_preset())


class IpdDevice(Device):
    amp_type = "IPD"

    def __init__(self, ip, report=ignore_report):
        super().__init__(ip, report)
        self._link = IpdLink(ip, pause_s=_PACKET_PAUSE_S)
        self._muted_during_job = set()
        """Outputs that were muted on request, see _mute_on_request()."""

    def close(self):
        self._link.close()

    # ---------- Single values ----------

    def _connection_fault(self, error):
        return UserError(f"IPD {self.ip}: {error}. {_BUSY_HINT}")

    def _read_block(self, addresses):
        """If a value does not come, a new connection helps (observed at the amplifier)."""
        attempts = 4
        for attempt in range(1, attempts + 1):
            try:
                return self._link.read(addresses, _READ_ROUNDS)
            except OSError as error:
                self._link.close()
                if attempt == attempts:
                    raise self._connection_fault(error) from error
                time.sleep(0.5)
        return {}

    def _read(self, addresses, text=None):
        """{address: bytes}. text: German text for the progress."""
        addresses = list(addresses)
        values = {}
        for start in range(0, len(addresses), _ADDRESSES_PER_READ):
            self._mute_on_request()
            end = start + _ADDRESSES_PER_READ
            values.update(self._read_block(addresses[start:end]))
            if text:
                self.report(text, end / len(addresses))
        return values

    def _read_fresh(self, address):
        """An answer can be one frame late, so ask three times and take the last one."""
        for _ in range(3):
            value = self._read_block([address])[address]
            time.sleep(0.02)
        return value

    def _read_name(self, slot=0):
        """Name of a slot; 0 is the loaded preset."""
        return decode_text(self._read_fresh(slot_name(slot)))

    def _send(self, address, value):
        packet = write_packet(address, value)
        # The link repeats refused packets. After a lost connection nobody knows whether a button
        # was pressed, so only other values are sent again
        repetitions = 0 if address in BUTTONS else 3
        for _ in range(repetitions):
            try:
                self._link.send(packet)
                return
            except OSError:
                self._link.close()
                time.sleep(0.5)
        try:
            self._link.send(packet)
        except OSError as error:
            raise self._connection_fault(error) from error

    def _press(self, button):
        self._send(button, PRESSED)
        time.sleep(environment.ipd_pause_s)
        self._send(button, RELEASED)
        time.sleep(environment.ipd_pause_s / 3)

    # ---------- Many values ----------

    def _send_all(self, addresses, wanted, text):
        count = len(addresses)
        for i, address in enumerate(addresses):
            self._send(address, wanted[address])
            if i % _REPORT_INTERVAL == 0:
                self.report(f"{text}: noch {count - i} Werte", i / count)
        self._read_fresh(SLOT_NUMBER)  # Flushes answers that are out of date

    @staticmethod
    def _not_accepted(differences):
        names = ", ".join(PRESET_ADDRESSES[address] for address in differences)
        return UserError("Diese Werte nimmt die IPD nicht an: " + names[:300])

    def _write(self, wanted, text):
        """Send the differences and read everything back, until it is right."""
        differences = _find_differences(self._read(wanted), wanted)
        for _ in range(_MAX_WRITE_ROUNDS):
            if not differences:
                return
            self._send_all(differences, wanted, text)
            check_text = f"{text}: Kontrolle" if len(wanted) > _MANY_VALUES else None
            differences = _find_differences(self._read(wanted, check_text), wanted)
        if differences:
            raise self._not_accepted(differences)

    def _unlink(self):
        """Otherwise writing channel A would also change channel B."""
        self._write(_UNLINKED, "Kopplung lösen")

    def _write_preset(self, preset, current):
        """current: what was read just before. Returns (number of changes, number of values).

        Afterwards every value was read back and the outputs are muted.
        """
        wanted = {**ipd.encode_preset(preset), **_ALL_MUTED}
        self.report("Ausgänge stumm", 0)
        self._mute()
        self._unlink()
        current = {**current, **_ALL_MUTED, **_UNLINKED}
        differences = _find_differences(current, wanted)
        change_count = len([address for address in differences if address not in LINKS])
        for _ in range(_MAX_WRITE_ROUNDS):
            differences.sort(key=lambda address: address in LINKS)
            self._send_all(differences, wanted, "Schreiben")
            current = self._read(wanted, "Kontrolle")
            differences = _find_differences(current, wanted)
            if not differences:
                return change_count, len(wanted)
            if any(address not in LINKS for address in differences):
                self._unlink()
                differences = list(dict.fromkeys([*differences, *LINKS]))
        raise self._not_accepted(_find_differences(current, wanted))

    # ---------- Mutes ----------

    def _read_mutes(self):
        values = self._read_block(OUTPUT_MUTES)
        return [values[address] != MUTED for address in OUTPUT_MUTES]

    def _mute(self):
        self._write(_ALL_MUTED, "Stumm schalten")

    def _mute_unless_locked(self):
        """A locked preset keeps the mutes that are stored in it."""
        self._write_mutes_unless_locked(_ALL_MUTED)

    def _write_mutes_unless_locked(self, mutes, text="Mute"):
        try:
            self._write(mutes, text)
        except UserError:
            if self._read_fresh(RIGHTS)[-1] & _MAY_CHANGE:
                raise  # Something else is wrong, the user has to know

    def _open_allowed(self, opened, write):
        """write: self._write or self._write_mutes_unless_locked. Returns what was opened."""
        allowed = self._allowed_to_open(opened)
        write(_encode_mutes(allowed), "Mute")
        still_allowed = self._allowed_to_open(allowed)
        if still_allowed != allowed:  # Somebody muted meanwhile
            write(_encode_mutes(still_allowed), "Mute")
        return still_allowed

    def _mute_on_request(self):
        """Muting must not wait until a long reading has finished, so this is called between its
        blocks. If a mute is not taken, the next call or the observation tries again."""
        for channel in self.muted_channels() - self._muted_during_job:
            self._send(OUTPUT_MUTES[channel], MUTED)
            if self._read_fresh(OUTPUT_MUTES[channel]) == MUTED:
                self._muted_during_job.add(channel)

    def _keep_muting(self, steps):
        """For times when the IPD may ignore a mute or open again. About 1 s for each step."""
        for _ in range(steps):
            for address in OUTPUT_MUTES:
                self._send(address, MUTED)
            time.sleep(environment.ipd_pause_s / 3)
        self._mute()

    @contextlib.contextmanager
    def _muted_after_fault(self, steps):
        """Around everything that can open the outputs: whatever fails, mute them."""
        try:
            yield
        except FAULTS as error:
            self.report("Fehler, schalte stumm. Ausgänge können offen sein", 0)
            try:
                self._keep_muting(steps)
            except FAULTS:
                self.may_be_open = True
                raise UserError(f"{error} {_MAYBE_OPEN}") from error
            raise

    # ---------- Presets ----------

    def read_active_slot(self):
        slot = struct.unpack(">L", self._read_fresh(SLOT_NUMBER))[0]
        return slot if 1 <= slot <= SLOTS else None

    def read_slot_names(self):
        """100 names, '' for empty slots."""
        addresses = [slot_name(slot) for slot in range(1, SLOTS + 1)]
        values = self._read(addresses, "Platznamen")
        names = [decode_text(values[address]) for address in addresses]
        return ["" if name == _EMPTY_SLOT else name for name in names]

    def _read_settings(self, text="Lesen"):
        self._read_fresh(SLOT_NUMBER)
        return self._read(PRESET_ADDRESSES, text)

    def _describe(self, settings):
        values = {address: ipd.decode_value(address, data) for address, data in settings.items()}
        preset = ipd.create_preset(values, self._read_name() or "IPD", "")
        preset["aus_amp"] = self.ip
        return preset

    def read_preset(self):
        return self._describe(self._read_settings())

    def _check_access(self, *, to_save=False):
        if is_standby(self._read_fresh(STATUS)):
            raise UserError("Die IPD ist im Standby. Bitte erst einschalten.")
        rights = self._read_fresh(RIGHTS)[-1]
        if not rights & _MAY_CHANGE or (to_save and not rights & _MAY_SAVE):
            raise UserError(
                "Das geladene IPD-Preset ist gesperrt. Bitte ein offenes Preset laden; "
                "die Sperre umgehe ich nicht."
            )

    def send_preset(self, preset, *, mute="vorher", agreed_risks=()):
        """mute: "vorher" as before, "stumm" all muted, "preset" as in the preset.

        Asks with LOUDER_ERROR, before anything is changed, if there are other risks than agreed.
        """
        preset = ipd.without_link(preset)
        self._check_access()
        settings = self._read_settings("Stand sichern")
        before = self._describe(settings)
        opened = {
            "vorher": [channel["offen"] for channel in before["kanaele"]],
            "stumm": [False] * CHANNELS,
            "preset": [channel["offen"] for channel in preset["kanaele"]],
        }[mute]
        risks = find_risks(
            before,
            preset,
            opened,
            largest_increase=lambda output: largest_increase(before, preset, output),
            is_empty=_is_empty(preset),
        )
        require_agreement(risks, agreed_risks)
        backup = store_preset(self.ip, before, "vor_Uebertragung")
        change_count, value_count = self._write_preset(preset, settings)
        opened = self._open_allowed(opened, self._write)
        return {
            "geschrieben": change_count,
            "geprueft": value_count,
            "sicherung": backup,
            "offen": [bool(is_open) for is_open in opened],
            "warnungen": [],
        }

    def _select_slot(self, slot):
        for _ in range(_ATTEMPTS):
            self._send(SLOT_NUMBER, _encode_slot(slot))
            if self._read_fresh(SLOT_NUMBER) == _encode_slot(slot):
                return
        raise UserError("Die IPD übernimmt die Platznummer nicht")

    def load_slot(self, slot, *, mute="vorher"):
        """mute: "vorher" as before, "stumm" all muted. Returns the preset with the mutes that are
        stored in the slot.

        CAUTION: the IPD opens its outputs as stored in the slot until they are muted again. If the
        preset is locked, they stay like that, see find_open_outputs().
        """
        name = self._read_name(slot)
        opened = self._read_mutes()
        # A locked preset does not let us mute, but loading another one is possible
        self._mute_unless_locked()
        self.report(f"Platz {slot} laden", 0.3)
        self._select_slot(slot)
        with self._muted_after_fault(_LOADING_STEPS):
            self._press(LOAD_SLOT)
            # First the mutes. Reading everything else takes seconds
            stored_mutes = {address: self._read_fresh(address) for address in OUTPUT_MUTES}
            self._mute_unless_locked()
            self._check_loaded_name(name)
            preset = self._describe({**self._read_settings(), **stored_mutes})
            if mute == "vorher":
                self._open_allowed(opened, self._write_mutes_unless_locked)
        return preset

    def _check_loaded_name(self, slot_name_before):
        loaded_name = self._read_name()
        is_empty = slot_name_before == _EMPTY_SLOT
        if loaded_name != (_EMPTY_SLOT_LOADED if is_empty else slot_name_before):
            raise UserError(
                f"Nach dem Laden heißt das Preset „{loaded_name}“ statt „{slot_name_before}“"
            )

    def _rename(self, name, encoded_name):
        for _ in range(_ATTEMPTS):
            self._send(PRESET_NAME, encoded_name.ljust(TEXT_SIZE))
            if self._read_name() == name:
                return
        raise UserError("Die IPD übernimmt den Namen nicht, nichts gespeichert")

    def save_slot(self, preset, slot, name, *, replaced_name=None):
        """Send a preset and save it. replaced_name: what the user agreed to overwrite."""
        name = name.strip()  # The IPD fills its names with spaces
        encoded_name = name.encode("ascii", "replace")
        if not 1 <= len(encoded_name) <= TEXT_SIZE or b"?" in encoded_name:
            raise UserError("Name: 1 bis 16 Zeichen, ohne Umlaute")
        preset = ipd.without_link(preset)
        old_names = self.read_slot_names()
        check_slot_is_free(old_names, slot, replaced_name)
        self._check_access()
        old_preset = self.load_slot(slot, mute="stumm")  # The IPD saves only to the loaded slot
        backup = None
        old_name = old_names[slot - 1]
        if old_name:
            backup = store_preset(self.ip, old_preset, f"Platz{slot:03d}_{old_name}")
        self._check_may_save_to_loaded_slot(slot)
        written = self._write_preset(preset, ipd.encode_preset(old_preset))
        self._save_to_loaded_slot(preset, slot, name, encoded_name)
        check_saved(old_names, self.read_slot_names(), slot, name)
        self._check_slot(preset, slot)
        return {
            "geschrieben": written[0],
            "geprueft": written[1],
            "sicherung": backup,
            "alt": backup,
            "platz": slot,
            "name": name,
            "offen": self._read_mutes(),
            "warnungen": [],
        }

    def _check_may_save_to_loaded_slot(self, slot):
        """Only the loaded preset tells whether it is locked."""
        try:
            self._check_access(to_save=True)
        except UserError as error:
            opened = self.find_open_outputs()
            state = _MAYBE_OPEN if opened is None else "ACHTUNG: Die Endstufe ist offen!"
            if opened == []:
                state = "Die Endstufe ist stumm."
            text = f"Auf Platz {slot} nichts gespeichert, sein Preset ist jetzt geladen."
            raise UserError(f"{text} {error} {state}") from error

    def _save_to_loaded_slot(self, preset, slot, name, encoded_name):
        """The slot stores the mutes, too. So they have to be right for a moment."""
        opened = [channel["offen"] for channel in preset["kanaele"]]
        self._check_may_open()
        with self._muted_after_fault(_LOADING_STEPS):
            self._write(_encode_mutes(opened), "Mute fürs Speichern")
            self._rename(name, encoded_name)
            if self._read_fresh(SLOT_NUMBER) != _encode_slot(slot):
                raise UserError("Die Platznummer stimmt nicht mehr, nichts gespeichert")
            self._check_may_open()
            self.report(f"Speichern auf Platz {slot}", 0.9)
            self._press(SAVE_SLOT)
            self._mute()

    def _check_slot(self, preset, slot):
        """Load the slot again and compare everything."""
        stored = ipd.encode_preset(self.load_slot(slot, mute="stumm"))
        differences = _find_differences(stored, ipd.encode_preset(preset))
        if differences:
            raise UserError(f"Der Platz enthält {len(differences)} andere Werte als das Preset")

    # ---------- Name and standby ----------

    def _is_on(self):
        return not is_standby(self._read_fresh(STATUS))

    def change_device(self, *, name=None, lock=None):
        """Name of the amplifier. None: only read.

        A locked front panel can only be opened with its password, so the lock is not offered.
        """
        if lock is not None:
            raise UserError("Die Sperre an der IPD ist hier nicht eingebaut")
        encoded = None if name is None else encode_device_name(name, TEXT_SIZE, b" ")
        for _ in range(4):
            current_name = decode_text(self._read_fresh(DEVICE_NAME))
            if encoded is None or current_name == name.strip():
                return {"name": current_name, "sperre": None, "an": self._is_on()}
            self._send(DEVICE_NAME, encoded)
        raise UserError(
            "Die IPD hat den Namen nicht übernommen (vielleicht fehlt ihr gerade das Recht dazu)"
        )

    def _wait_until_mutes_are_stored(self):
        """The IPD remembers its mutes only after about 9 s without a connection (measured
        23.12.2026). Otherwise it would start open."""
        self._link.close()
        for step in range(_SAVING_MUTES_STEPS):
            remaining = _SAVING_MUTES_STEPS - step
            text = f"Die IPD merkt sich „stumm“, noch {remaining} s"
            self.report(text, step / _SAVING_MUTES_STEPS)
            time.sleep(environment.ipd_pause_s / 3)

    def _wait_for_power(self, turn_on):
        for _ in range(_ATTEMPTS):
            time.sleep(environment.ipd_pause_s / 2)
            try:
                if self._is_on() == turn_on:
                    return
            except (UserError, OSError):
                self._link.close()  # It closes the connection while switching
        raise UserError("Die IPD hat nicht geschaltet")

    def switch_power(self, *, turn_on=None):
        """On or standby. Muted afterwards. None: only read."""
        is_on = self._is_on()
        if turn_on is None or turn_on == is_on:
            return {"an": is_on}
        if turn_on:
            self._switch_on()
        else:
            self._switch_to_standby()
        return {"an": turn_on}

    def _switch_on(self):
        """It can start open and ignores mutes at first."""
        with self._muted_after_fault(_POWER_ON_STEPS):
            self._send(POWER_ON, PRESSED)
            time.sleep(environment.ipd_pause_s / 3)
            self._send(POWER_ON, RELEASED)
            time.sleep(environment.ipd_pause_s / 2)
            self._wait_for_power(True)
            self.report("Warte, bis die IPD sicher stumm ist", 0.5)
            self._keep_muting(_POWER_ON_STEPS)

    def _switch_to_standby(self):
        self._mute()
        self._wait_until_mutes_are_stored()
        try:
            self._send(STANDBY, PRESSED)
        except (UserError, OSError):
            self._link.close()  # Sometimes it switches without an answer. Checked below
        self._wait_for_power(False)
