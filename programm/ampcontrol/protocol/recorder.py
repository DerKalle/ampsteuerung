# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Writes the readings of all amplifiers into a CSV file, and unusual events into the log."""

import os
import time

from ..storage import describe_fault, sync_recent_files, try_all

_MISSING_MS = 1500
_LIMITER_DB = 3
_LIMITER_SECONDS = 3
_HEADER = (
    "Zeit;Amp;Eingang max (CVR V, IPD dB);Eingang Mittel V;Ausgang max;"
    "Ausgang effektiv je Sekunde V;Limiter max dB;Strom max A;V x A max;V x A Mittel;"
    "Dauer 30 s V;Temperatur;Standby;Fehler\n"
)


def _join(values):
    return " ".join(str(value).replace(".", ",") for value in values or [])


def _format(values):
    texts = (f"{value:.3f}".rstrip("0").rstrip(".") for value in values)
    return " ".join(texts).replace(".", ",")


def _describe_faults(state):
    """Connection faults, and what the amplifier itself reports."""
    readings = state["mess"]
    faults = [state["fehler"], "Schutzschaltung" if readings.get("schutz") else ""]
    for channel, fault in enumerate(readings.get("stoerung") or []):
        faults.append(f"Kanal {channel + 1} {fault}" if fault else "")
    return ", ".join(filter(None, faults)).replace(";", ",")


def _create_row(amp, second, state):
    is_cvr = amp.amp_type == "CVR"  # The IPD reports decibels, they have no mean
    columns = [
        time.strftime("%H:%M:%S"),
        amp.display_name(),
        _format(second.highest("ein")),
        _format(second.mean("ein")) if is_cvr else "",
        _format(second.highest("aus")),
        _format(second.rms("aus")) if is_cvr else "",
        _format(second.highest("red")),
        _format(second.highest("strom")),
        _format(second.highest("va")),
        _format(second.mean("va")),
        _format(second.highest("dauer")),
        _join(state["mess"].get("temp")),
        "1" if state["standby"] else "0",
        _describe_faults(state),
    ]
    return ";".join(columns) + "\n"


class _Watcher:
    """Notices when an amplifier disappears, protects itself or limits for a longer time."""

    def __init__(self, amp, controller, is_missing):
        self._amp = amp
        self._controller = controller
        self._was_missing = is_missing
        self._was_protecting = False
        self._channel_faults = {}
        self._limiting_seconds = {}

    def _log(self, text):
        self._controller.log(f"{self._amp.display_name()}{text}")

    def _watch_channel_faults(self, faults):
        """Only the CVR reports them."""
        for channel, fault in enumerate(faults):
            previous = self._channel_faults.get(channel, "")
            if fault != previous:
                self._log(f" Kanal {channel + 1}: {fault or previous + ' vorbei'}")
            self._channel_faults[channel] = fault

    def update(self, readings, is_missing):
        if is_missing != self._was_missing:
            self._log(": " + ("keine Daten mehr" if is_missing else "wieder da"))
        is_protecting = bool(readings.get("schutz"))
        if is_protecting != self._was_protecting:
            self._log(": Schutzschaltung " + ("AKTIV" if is_protecting else "wieder aus"))
        self._was_missing = is_missing
        self._was_protecting = is_protecting
        self._watch_channel_faults(readings.get("stoerung") or [])
        for channel, reduction in enumerate(readings.get("red") or []):
            is_limiting = abs(reduction) >= _LIMITER_DB and not is_missing
            seconds = self._limiting_seconds.get(channel, 0) + 1 if is_limiting else 0
            self._limiting_seconds[channel] = seconds
            if seconds == _LIMITER_SECONDS:
                self._log(f" Kanal {channel + 1}: Limiter seit 3 s über 3 dB")


def _record_amp(amp, controller, watchers):
    """Returns the row for the file, None for an amplifier that was never there."""
    state = amp.describe()
    age = state["alter_ms"]
    is_missing = age is None or age > _MISSING_MS
    second = amp.statistics.take_second()
    amp.statistics.update_history(second, state["mess"].get("temp"), is_missing=is_missing)
    if age is None:
        return None
    if amp not in watchers:
        watchers[amp] = _Watcher(amp, controller, is_missing)
    watchers[amp].update(state["mess"], is_missing)
    return _create_row(amp, second, state)


class _CsvFile:
    """Opened with the first rows, and again later if the disk was full."""

    def __init__(self, folder):
        self._path = os.path.join(folder, time.strftime("messwerte_%y%m%d_%H%M%S.csv"))
        self._file = None

    def write(self, text):
        if not self._file:
            file = open(self._path, "w", encoding="utf-8")  # noqa: SIM115  open until the end
            self._file = file
            text = _HEADER + text
        self._file.write(text)
        self._file.flush()

    def close(self):
        if self._file:
            self._file.close()


def _record_second(get_amps, controller, watchers, file):
    """Returns a German fault text or ''. It is mostly a full disk."""
    amps = [amp for amp in get_amps() if not amp.is_borrowed]
    rows = [_record_amp(amp, controller, watchers) for amp in amps]
    text = "".join(row for row in rows if row)
    faults = try_all(controller.write_files, sync_recent_files, lambda: file.write(text))
    return describe_fault(faults[0]) if faults else ""


def record(get_amps, controller, folder, stop_event):
    """One row for each amplifier and second. Starts with the first amplifier."""
    while not get_amps():
        if stop_event.wait(1.0):
            return
    file = _CsvFile(folder)
    watchers = {}
    has_failed = False
    while not stop_event.wait(1.0):
        try:
            fault = _record_second(get_amps, controller, watchers, file)
        except Exception as error:  # noqa: BLE001  recording and remembering must go on
            fault = str(error) or type(error).__name__
        if fault and not has_failed:
            controller.log(f"Aufzeichnung gestört: {fault}")
        has_failed = bool(fault)
    try_all(file.close)  # Writes the rest, which fails on a full disk
