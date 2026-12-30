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
_POINTS_PER_OCTAVE = 48
_FREQUENCIES = [10 * 2 ** (i / _POINTS_PER_OCTAVE) for i in range(527)]


def _parse_row(line):
    """Return [Hz, dB, degrees], or None for comments and incomplete rows."""
    line = line.strip()
    if not line or not (line[0].isdigit() or line[0] == "."):
        return None
    has_separator = re.search(r"[;\t ]", line)  # Otherwise commas separate the columns
    columns = re.split(r"[;\t ]+", line) if has_separator else line.split(",")
    texts = [text for text in (column.strip(", ") for column in columns) if text]
    try:
        row = [float(text.replace(",", ".")) for text in texts[:3]]
    except ValueError:
        return None
    return row if len(row) == 3 and row[0] > 0 else None


def _parse_text(text):
    """REW: File, Export, Export measurement as text."""
    rows = [_parse_row(line) for line in text.replace("\r", "\n").split("\n")]
    rows = sorted(row for row in rows if row)
    if len(rows) < _MIN_ROWS:
        raise PresetError(
            "Keine REW-Messung mit Phase gefunden. In REW: File, Export, "
            "Export measurement as text, mit Phase."
        )
    return rows


def _unwrap_phases(rows, delay_ms):
    """Continuous phase in degrees, with the given delay removed."""
    phases = []
    turns = 0.0
    for frequency, _, phase in rows:
        value = phase + 360 * frequency * delay_ms / 1000 + turns
        while phases and value - phases[-1] > 180:
            value -= 360
            turns -= 360
        while phases and value - phases[-1] < -180:
            value += 360
            turns += 360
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
