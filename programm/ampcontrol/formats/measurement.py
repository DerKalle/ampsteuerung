# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Measurements of loudspeakers, imported from text files of Room EQ Wizard (REW)."""

import cmath
import math
import re
import time

from .common import PresetError, check_range

MEASUREMENT_FORMAT = "tmf-messung/1"
LATENCY_MS = {"CVR": 1.778, "IPD": 0.537, "": 0.0}
"""Latency of the amplifiers, measured. '' means measured without one of them."""

_CENTIMETRES_PER_MS = 34.3
_MIN_ROWS = 20
_MAX_HZ = 1e6
_MAX_DB = 1000
_EXPORT_HELP = (
    "Bitte in REW neu exportieren: „Use computer's number format“ ausschalten und unter Export, "
    "Set text delimiter, Tab oder Leerzeichen wählen."
)
_POINTS_PER_OCTAVE = 48
_FREQUENCIES = [10 * 2 ** (i / _POINTS_PER_OCTAVE) for i in range(527)]


def _starts_with_number(line):
    return line[:1].isdigit() or line[:1] == "."


def _split_row(line):
    """The first three columns as text. Commas only separate them if nothing else does."""
    has_separator = re.search(r"[;\t ]", line)
    columns = re.split(r"[;\t ]+", line) if has_separator else line.split(",")
    return [text for text in (column.strip(", ") for column in columns) if text][:3]


def _parse_row(line):
    """Return [Hz, dB, degrees], or None if the line is no complete row."""
    texts = _split_row(line)
    joined = "".join(texts)
    if len(texts) < 3 or ("," in joined and "." in joined):  # One of them groups the thousands
        return None
    try:
        frequency, level, phase = (float(text.replace(",", ".")) for text in texts)
    except ValueError:
        return None
    is_usable = 0 <= frequency <= _MAX_HZ and abs(level) <= _MAX_DB and math.isfinite(phase)
    return [frequency, level, phase] if is_usable else None


def _has_decimal_commas_as_separators(lines):
    """Rows like 20,0,75,2,-12,3 or 1,234.5,75.2,-12.3, which cannot be read for certain."""
    rows = [line.rstrip(", ") for line in lines if not re.search(r"[;\t ]", line)]
    column_counts = {row.count(",") + 1 for row in rows}
    has_points = any("." in row for row in rows)
    return len(column_counts) > 1 or (not has_points and max(column_counts, default=0) > 3)


def _looks_like_numbers(line):
    texts = _split_row(line)
    return len(texts) == 3 and all(re.fullmatch(r"[-+]?[\d.,']+", text) for text in texts)


def _unreadable_row(line):
    return PresetError(f"Diese Zeile ist nicht lesbar: „{line[:40]}“. {_EXPORT_HELP}")


def _require_all_rows(lines, rows):
    """A file that is only partly readable would give a wrong curve without any notice."""
    first = next(index for index, row in enumerate(rows) if row)
    for index, (line, row) in enumerate(zip(lines, rows)):
        is_title = index < first and not _looks_like_numbers(line)  # For example a date
        if not row and not is_title:
            raise _unreadable_row(line)
    if _has_decimal_commas_as_separators(lines[first:]):
        raise PresetError(f"Komma trennt hier Spalten und Nachkommastellen. {_EXPORT_HELP}")
    frequencies = [row[0] for row in rows[first:]]
    if frequencies not in (sorted(frequencies), sorted(frequencies, reverse=True)):
        raise PresetError(f"Die Frequenzen springen hin und her. {_EXPORT_HELP}")


def _parse_text(text):
    """REW: File, Export, Export measurement as text. Files with the ending .frd look the same."""
    lines = [line.strip() for line in text.replace("\r", "\n").split("\n")]
    lines = [line for line in lines if _starts_with_number(line)]
    rows = [_parse_row(line) for line in lines]
    unreadable = [line for line, row in zip(lines, rows) if not row and _looks_like_numbers(line)]
    if len(unreadable) >= _MIN_ROWS:
        raise _unreadable_row(unreadable[0])
    if sum(1 for row in rows if row and row[0] > 0) < _MIN_ROWS:
        raise PresetError(
            "Keine REW-Messung mit Phase gefunden. In REW: File, Export, "
            "Export measurement as text, mit Phase."
        )
    _require_all_rows(lines, rows)
    rows = sorted(row for row in rows if row and row[0] > 0)
    if not any(phase for _, _, phase in rows):  # REW writes 0.0 if it has none
        raise PresetError(
            "Die Messung enthält keine Phase, überall steht 0. Bitte in REW mit „Measure“ (Sweep) "
            "messen, nicht mit dem RTA, und neu exportieren."
        )
    return rows


def _unwrap_phases(rows, delay_ms):
    """Continuous phase in degrees, with the given delay removed."""
    phases = []
    for frequency, _, phase in rows:
        value = phase + 360 * frequency * delay_ms / 1000
        if phases:
            value -= 360 * math.ceil((value - phases[-1] - 180) / 360)
        phases.append(value)
    return phases


def _resample(rows, delay_ms):
    """Interpolate to 48 points per octave."""
    phases = _unwrap_phases(rows, delay_ms)
    points = []
    i = 0
    for frequency in _FREQUENCIES:
        if not rows[0][0] <= frequency <= rows[-1][0]:
            continue
        while rows[i + 1][0] < frequency:
            i += 1
        (low, low_db, _), (high, high_db, _) = rows[i], rows[i + 1]
        share = (frequency - low) / ((high - low) or 1)
        level = low_db + share * (high_db - low_db)
        phase = phases[i] + share * (phases[i + 1] - phases[i])
        wrapped = (phase + 180) % 360 - 180
        points.append([round(frequency, 3), round(level, 3), round(wrapped, 2)])
    return points


def _sum_near_field(parts):
    """Sum of cone and ports, weighted by diameter. parts: [(points, diameter, count)]"""
    reference = parts[0][1] * parts[0][2]
    curves = [
        ({point[0]: point for point in points}, diameter, count)
        for points, diameter, count in parts
    ]
    common = set.intersection(*(set(curve) for curve, _, _ in curves))
    result = []
    for frequency in sorted(common):
        total = 0
        for curve, diameter, count in curves:
            _, level, phase = curve[frequency]
            pressure = cmath.rect(10 ** (level / 20), math.radians(phase))
            total += pressure * diameter * count / reference
        level = 20 * math.log10(abs(total) + 1e-12)
        phase = math.degrees(cmath.phase(total))
        result.append([frequency, round(level, 3), round(phase, 2)])
    return result


def _read_part(part, delay_ms):
    points = _resample(_parse_text(part["text"]), delay_ms)
    diameter = check_range("Durchmesser", part.get("durchmesser") or 1, 0.1, 500)
    count = int(check_range("Anzahl", part.get("anzahl") or 1, 1, 50))
    return points, diameter, count


def create_measurement(box, parts, *, amp="", distance_cm=0.0, note="", has_time_reference=False):
    """Import one measurement. parts: [{"text", "durchmesser", "anzahl"}]

    Several parts are near field measurements of cone and ports.
    """
    if amp not in LATENCY_MS:
        raise PresetError("Endstufe der Messung unbekannt")
    distance_ms = check_range("Abstand", distance_cm, -500, 5000) / _CENTIMETRES_PER_MS
    read_parts = [_read_part(part, LATENCY_MS[amp] + distance_ms) for part in parts]
    points = _sum_near_field(read_parts) if len(read_parts) > 1 else read_parts[0][0]
    if len(points) < _POINTS_PER_OCTAVE:
        raise PresetError("Die Messung deckt weniger als eine Oktave ab")
    return {
        "format": MEASUREMENT_FORMAT,
        "box": box,
        "zeit": time.strftime("%Y-%m-%d %H:%M"),
        "amp": amp,
        "abstand_cm": distance_cm,
        "teile": len(parts),
        "notiz": note,
        "zeitreferenz": bool(has_time_reference),
        "punkte": points,
    }
